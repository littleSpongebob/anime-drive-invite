"""动漫驱动应用尝鲜目录。只读华为接口，输出可公开的邀请与名额。"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

BUNDLE = 'com.zhike.repose.anime'
FIRST_DIRECT_SHARE = 1012064
API = 'https://connect-api.cloud.huawei.com'
SHARE_LINK = re.compile(r'https://appgallery\.huawei\.com/(?:link/invite-test-wap|app/test)\?taskId=[A-Za-z0-9_-]{1,128}')
CODE = re.compile(r'[A-Za-z0-9_-]{1,64}')
MAX_RESPONSE = 4 * 1024 * 1024
MAX_PUBLIC_COUNT = 2**31 - 1
MAX_DATE_MS = 8640000000000000  # JavaScript Date 可表示的上限


class UpstreamError(Exception):
    """对外和日志都不包含华为响应正文或请求中的凭证。"""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise UpstreamError('unexpected_redirect')


def request_api(path, headers, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, headers={'Content-Type': 'application/json', **headers})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=6) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise UpstreamError('response_too_large')
        result = json.loads(raw)
    except (OSError, ValueError, urllib.error.URLError, RecursionError) as exc:
        raise UpstreamError('upstream_unavailable') from exc
    if not isinstance(result, dict):
        raise UpstreamError('invalid_response')
    return result


def integer(value, default=0):
    s = str(value)
    return int(s) if s.isascii() and s.isdigit() and len(s) <= 20 else default


def active(record, now):
    return 0 < integer(record.get('startTime')) <= now < integer(record.get('endTime'))


def package_code(item):
    return max((integer(p.get('versionCode')) for p in item.get('packageList', []) if isinstance(p, dict)), default=0)


class AppGallery:
    """限定应用和查询端点，访问凭证只在进程内使用。"""
    def __init__(self, client_id, client_secret, app_id, group='', request=request_api):
        self.app_id = app_id
        self.client_id = client_id
        self.secret = client_secret
        self.group = group
        self.request = request
        self.access_token = ''
        self.expiration = 0

    def _headers(self):
        if self.expiration <= time.monotonic():
            auth = self.request('/api/oauth2/v1/token', {}, {
                'grant_type': 'client_credentials', 'client_id': self.client_id, 'client_secret': self.secret
            })
            self.access_token = auth.get('access_token')
            if not isinstance(self.access_token, str) or not self.access_token:
                raise UpstreamError('authentication_failed')
            self.expiration = time.monotonic() + max(0, integer(auth.get('expires_in')) - 90)
        return {'Authorization': 'Bearer ' + self.access_token, 'client_id': self.client_id, 'appId': self.app_id}

    def _get(self, path, query=None, body=None):
        if query:
            path += '?' + urllib.parse.urlencode(query)
        data = self.request(path, self._headers(), body)
        status = data.get('ret', {}).get('code', data.get('rtnCode'))
        if str(status) != '0':
            self.expiration = 0
            raise UpstreamError('query_rejected')
        return data

    def _code(self, group_id, now, *, include_full=False):
        result = self._get('/api/app-test/v1/test-group/invitation-code', {'groupId': group_id})
        if 'invitationCodes' not in result:
            raise UpstreamError('missing_invitation_codes')
        codes = result['invitationCodes']
        if codes is None:
            codes = []
        if isinstance(codes, dict):
            codes = [codes]
        if not isinstance(codes, list) or not all(isinstance(c, dict) for c in codes):
            raise UpstreamError('invalid_invitation_codes')
        choices = []
        for c in codes:
            if integer(c.get('status')) != 1 or not active(c, now):
                continue
            left = integer(c.get('waitInviteNum'), -1)
            if left < 0:
                raise UpstreamError('missing_invitation_count')
            if left and (not isinstance(c.get('invitationCode'), str) or not CODE.fullmatch(c['invitationCode'])):
                continue
            if left or include_full:
                choices.append(c)
        # 同一群组可能有多个码。只展示所分享的那个码的余额，不能把多个码的名额相加。
        return max(choices, key=lambda c: (integer(c['waitInviteNum']) > 0, integer(c['endTime'])), default=None)

    def latest(self, now=None, *, include_full=False):
        now = int(time.time() * 1000) if now is None else now
        data = self._get('/api/publish/v3/version/brief-info/list', body={'packageName': BUNDLE, 'state': '0'})
        versions = data.get('versionList')
        if not isinstance(versions, list) or not all(isinstance(v, dict) and 'state' in v for v in versions):
            raise UpstreamError('missing_version_list')
        # 只看邀请测试，排除正式版、公开测试、旧分享分支和未审完的任务。
        eligible = [v for v in versions if integer(v.get('releaseType')) == 6
                    and integer(v.get('state'), -1) == 0 and integer(v.get('testType')) == 3
                    and v.get('versionId') and package_code(v) >= FIRST_DIRECT_SHARE]
        eligible.sort(key=lambda v: (package_code(v), integer(v.get('updateTime'))), reverse=True)
        full = None
        for v in eligible:
            detail = self._get('/api/publish/v3/app-info', {
                'appId': self.app_id, 'releaseType': 6, 'versionId': v['versionId']
            })
            info, test = detail.get('appInfo') or {}, detail.get('openTestInfo') or {}
            if str(info.get('versionId')) != str(v['versionId']) or info.get('packageName', BUNDLE) != BUNDLE:
                raise UpstreamError('unexpected_application')
            version = integer(info.get('versionCode'))
            if version != package_code(v) or not test or 'releaseState' not in info:
                raise UpstreamError('unexpected_version')
            if not 0 < integer(test.get('startTime')) < integer(test.get('endTime')):
                raise UpstreamError('invalid_test_period')
            if integer(info.get('releaseState'), -1) != 0 or not active(test, now):
                continue
            link = info.get('shareLink', '')
            task = test.get('testTaskInfo') or {}
            if not isinstance(link, str) or not SHARE_LINK.fullmatch(link):
                raise UpstreamError('invalid_share_link')
            if not isinstance(task.get('groupInfos'), list):
                raise UpstreamError('missing_test_groups')
            groups = [str(g['groupId']) for g in task['groupInfos'] if g.get('groupId')
                      and integer(g.get('bind')) == 1 and (not self.group or self.group == str(g['groupId']))]
            # 多群组时不能猜哪个允许邀请。保留后台明确选择的发布范围。
            if len(groups) > 1:
                raise UpstreamError('select_test_group')
            if not groups:
                continue
            invitation = self._code(groups[0], now, include_full=include_full)
            if not invitation:
                continue
            remaining = integer(invitation['waitInviteNum'])
            invited = integer(invitation.get('invitedNum'), -1)
            item = {'versionCode': version, 'bundle': BUNDLE, 'remaining': remaining,
                    'expiresAt': min(integer(test['endTime']), integer(invitation['endTime']))}
            if invited >= 0 and remaining + invited > 0:
                item['total'] = remaining + invited
            if remaining:
                item['link'] = link + '&invitationCode=' + invitation['invitationCode']
                return item
            if full is None:
                full = item
        return full


def catalog(latest, previous=None, now=None):
    """保持旧手机识别的 invitation 不变。独立的 quota 可在满员时显示零名额。"""
    result = {'schema': 1, 'bundle': BUNDLE, 'invitation': None}
    if latest is None:
        return result
    now = int(time.time() * 1000) if now is None else now
    version, until = latest.get('versionCode'), latest.get('expiresAt')
    if (latest.get('bundle') != BUNDLE or type(version) is not int or not FIRST_DIRECT_SHARE <= version <= MAX_PUBLIC_COUNT
            or type(until) is not int or not now < until <= MAX_DATE_MS):
        raise UpstreamError('invalid_invite')
    left = latest.get('remaining')
    if type(left) is not int or not 0 <= left <= MAX_PUBLIC_COUNT:
        raise UpstreamError('invalid_invitation_count')
    if left:
        link = latest.get('link')
        if not isinstance(link, str) or link.count('&invitationCode=') != 1:
            raise UpstreamError('invalid_invite')
        share, code = link.split('&invitationCode=')
        if not SHARE_LINK.fullmatch(share) or not CODE.fullmatch(code):
            raise UpstreamError('invalid_invite')
        result['invitation'] = {'link': link, 'versionCode': version, 'expiresAt': until}
    quota = {'remaining': left, 'expiresAt': until}
    if 'total' in latest:
        total = latest['total']
        if type(total) is not int or not max(1, left) <= total <= MAX_PUBLIC_COUNT:
            raise UpstreamError('invalid_invitation_count')
        quota['total'] = total
    # 避免查询时间变化引起空提交。只记录上次名额或邀请内容实际发生变化的时间。
    prior = (previous or {}).get('quota')
    stamp = prior.get('updatedAt') if isinstance(prior, dict) else None
    if (type(stamp) is int and 0 < stamp <= now and prior == {**quota, 'updatedAt': stamp}
            and previous.get('invitation') == result['invitation']):
        now = stamp
    result['quota'] = {**quota, 'updatedAt': now}
    return result
