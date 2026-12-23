"""单次同步。华为查询和 GitHub 发布分别在独立的步骤执行。"""
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from anime_invitation_data import AppGallery, BUNDLE, UpstreamError, catalog

FILE = 'invitation.json'


def text(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=True) + '\n'


def read_catalog(raw):
    obj = json.loads(raw)
    if not isinstance(obj, dict) or obj.get('schema') != 1 or obj.get('bundle') != BUNDLE:
        raise UpstreamError('unexpected_catalog')
    return obj


def prepare(path, env, gallery=AppGallery):
    values = [env[name] for name in ('AGC_CLIENT_ID', 'AGC_CLIENT_SECRET', 'AGC_APP_ID', 'AGC_GROUP_ID')]
    if not all(v.strip() for v in values):
        raise UpstreamError('missing_configuration')
    current = read_catalog(path.read_bytes())
    latest = gallery(*values).latest(include_full=True)
    result = catalog(latest, previous=current)
    if result == current:
        return False
    path.write_text(text(result), encoding='utf-8')
    return True


def request(route, method='GET', data=None):
    cmd = ['gh', 'api', '--hostname', 'github.com', '--method', method, route]
    if data is not None:
        cmd.extend(['--input', '-'])
    response = subprocess.run(cmd, input=text(data).encode() if data is not None else None,
                              capture_output=True, timeout=30, check=True)
    return json.loads(response.stdout)


def publish(path, repo, head, api=request):
    # 只发布已核对的目录，禁止覆盖另一发布者并发更新的内容。
    root = 'repos/' + repo
    remote = api(root + '/contents/' + FILE + '?ref=main')
    if remote.get('path') != FILE or remote.get('type') != 'file' or remote.get('encoding') != 'base64':
        raise UpstreamError('unexpected_target')
    current = read_catalog(base64.b64decode(remote['content']))
    candidate = read_catalog(path.read_bytes())
    if candidate != current:
        if api(root + '/commits/main')['sha'] != head:
            raise UpstreamError('stale_checkout')
        new = api(root + '/contents/' + FILE, 'PUT', {
            'branch': 'main', 'sha': remote['sha'],
            'message': '更新动漫驱动的测试邀请及剩余名额',
            'content': base64.b64encode(text(candidate).encode()).decode(),
        })
        if new['content']['path'] != FILE:
            raise UpstreamError('unconfirmed_update')
    else:
        # 仓库令牌提交不会自动构建分支型 Pages。若上次构建请求失败，下一次可以补发。
        build = api(root + '/pages/builds/latest')
        if build.get('status') in ('building', 'queued') or (build.get('status') == 'built' and build.get('commit') == head):
            return
        if api(root + '/commits/main')['sha'] != head:
            raise UpstreamError('stale_checkout')
    api(root + '/pages/builds', 'POST')


def main(mode, env):
    repo = env['GITHUB_REPOSITORY']
    if (env.get('GITHUB_ACTIONS') != 'true' or env.get('GITHUB_REF') != 'refs/heads/main'
            or env.get('GITHUB_EVENT_NAME') not in ('workflow_dispatch', 'schedule')
            or not re.fullmatch(r'[a-zA-Z0-9-]+/anime-drive-invite', repo)):
        raise UpstreamError('unexpected_source')
    path = Path(env['GITHUB_WORKSPACE']) / FILE
    if path.is_symlink() or not path.is_file():
        raise UpstreamError('missing_catalog')
    if mode == 'prepare':
        changed = prepare(path, env)
        with Path(env['GITHUB_OUTPUT']).open('a', encoding='utf-8') as output:
            print('changed=' + str(changed).lower(), file=output)
        print('目录有更新' if changed else '目录未变化')
    elif mode == 'publish':
        publish(path, repo, env['GITHUB_SHA'])
    else:
        raise UpstreamError('invalid_mode')


if __name__ == '__main__':
    try:
        main(sys.argv[1], os.environ)
    except (UpstreamError, KeyError, IndexError, ValueError, OSError, TypeError, AttributeError,
            RecursionError, subprocess.SubprocessError) as error:
        # 不将请求、访问令牌、响应内容或邀请地址写入可公开查看的运行日志。
        raise SystemExit(str(error) if isinstance(error, UpstreamError) else 'invitation_sync_failed') from None
