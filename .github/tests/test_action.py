"""单次邀请同步组件的离线测试。使用虚拟数据，不读取开发者凭证。"""
import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'actions/invitation'))
from invitation import BUNDLE, UpstreamError, main, prepare, publish, text

REPO = 'example/anime-drive-invite'
OLD = {'schema': 1, 'bundle': BUNDLE, 'invitation': None}
ENV = {'AGC_CLIENT_ID': 'fake-client', 'AGC_CLIENT_SECRET': 'fake-secret',
       'AGC_APP_ID': 'demo-app', 'AGC_GROUP_ID': 'fake-group'}


class ActionTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.path = Path(td.name)/'invitation.json'
        self.path.write_text(text(OLD))
        self.gallery = Mock()
        self.gallery.return_value.latest.return_value = {
            'bundle': BUNDLE, 'versionCode': 1012066, 'expiresAt': 4000000000000, 'remaining': 9, 'total': 40,
            'link': 'https://appgallery.huawei.com/app/test?taskId=test&invitationCode=fake',
            'client_secret': 'fake-secret'
        }
        self.calls = []
        self.head = 'HEAD'
        self.deployed = 'HEAD'

    def git_api(self, path, method='GET', data=None):
        self.calls.append((path, method))
        if method == 'PUT':
            self.assertEqual(path, 'repos/'+REPO+'/contents/invitation.json')
            self.assertEqual(data['sha'], 'original')
            self.assertEqual(data['branch'], 'main')
            self.assertEqual(base64.b64decode(data['content']), self.path.read_bytes())
            return {'content': {'path': 'invitation.json'}}
        if method == 'POST':
            self.assertEqual(path, 'repos/'+REPO+'/pages/builds')
            return {}
        if path.endswith('/pages/builds/latest'):
            return {'status': 'built', 'commit': self.deployed}
        if path.endswith('/commits/main'):
            return {'sha': self.head}
        return {'type': 'file', 'path': 'invitation.json', 'encoding': 'base64', 'sha': 'original',
                'content': base64.b64encode(text(OLD).encode()).decode()}

    def test_exact_scope_and_failure_preserves_catalog(self):
        self.assertTrue(prepare(self.path, ENV, self.gallery))
        self.assertFalse(prepare(self.path, ENV, self.gallery))
        self.gallery.assert_called_with('fake-client', 'fake-secret', 'demo-app', 'fake-group')
        before = self.path.read_bytes()
        for value in ENV.values():
            self.assertNotIn(value.encode(), before)
        self.gallery.return_value.latest.side_effect = UpstreamError('not_available')
        with self.assertRaises(UpstreamError):
            prepare(self.path, ENV, self.gallery)
        self.assertEqual(before, self.path.read_bytes())
        with self.assertRaises(UpstreamError):
            prepare(self.path, {**ENV, 'AGC_GROUP_ID': ''}, self.gallery)

    def test_unchanged_no_write_and_recover_stale_site(self):
        publish(self.path, REPO, 'HEAD', self.git_api)
        self.assertTrue(all(method == 'GET' for _, method in self.calls))
        self.deployed = 'older'
        publish(self.path, REPO, 'HEAD', self.git_api)
        self.assertEqual([m for _, m in self.calls if m != 'GET'], ['POST'])

    def test_only_publish_current_head(self):
        prepare(self.path, ENV, self.gallery)
        with self.assertRaisesRegex(UpstreamError, 'stale_checkout'):
            publish(self.path, REPO, 'old', self.git_api)
        self.assertTrue(all(method == 'GET' for _, method in self.calls))
        publish(self.path, REPO, self.head, self.git_api)
        self.assertEqual([m for _, m in self.calls if m != 'GET'], ['PUT', 'POST'])

    def test_reject_untrusted_contexts(self):
        env = {'GITHUB_ACTIONS':'true', 'GITHUB_REF':'refs/heads/main', 'GITHUB_EVENT_NAME':'workflow_dispatch',
               'GITHUB_REPOSITORY':REPO, 'GITHUB_WORKSPACE':str(self.path.parent)}
        for args in [{'GITHUB_EVENT_NAME':'pull_request'}, {'GITHUB_REF':'refs/heads/other'}, {'GITHUB_REPOSITORY':'somewhere/else'}]:
            with self.assertRaisesRegex(UpstreamError, 'unexpected_source'):
                main('prepare', {**env, **args})
