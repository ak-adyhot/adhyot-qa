import requests
from flask import current_app


JIRA_STATUS_MAP = {
    'To Do': 'active',
    'In Progress': 'active',
    'Done': 'completed',
    'Cancelled': 'cancelled',
    'On Hold': 'on_hold',
    'Concept': 'active',
    'Design': 'active',
    'Dev': 'active',
    'Pending Release': 'active',
    'Release': 'completed',
}


class JiraClient:
    def __init__(self):
        self.base_url = current_app.config.get('JIRA_BASE_URL', '').rstrip('/')
        self.email = current_app.config.get('JIRA_EMAIL', '')
        self.token = current_app.config.get('JIRA_API_TOKEN', '')
        self.auth = (self.email, self.token)
        self.headers = {'Accept': 'application/json'}

    def _get(self, path, params=None):
        url = f"{self.base_url}/rest/api/3/{path}"
        resp = requests.get(url, auth=self.auth, headers=self.headers, params=params, timeout=10)
        resp.raise_for_status()
        return resp.json()

    def _post(self, path, json=None):
        url = f"{self.base_url}/rest/api/3/{path}"
        headers = {**self.headers, 'Content-Type': 'application/json'}
        resp = requests.post(url, auth=self.auth, headers=headers, json=json, timeout=10)
        resp.raise_for_status()
        return resp.content and resp.json() or None

    def _put(self, path, json=None):
        url = f"{self.base_url}/rest/api/3/{path}"
        headers = {**self.headers, 'Content-Type': 'application/json'}
        resp = requests.put(url, auth=self.auth, headers=headers, json=json, timeout=10)
        resp.raise_for_status()
        return resp.content and resp.json() or None

    def rename_field(self, field_id, name):
        return self._put(f'field/{field_id}', json={'name': name})

    def set_issue_field(self, issue_key, field_id, value):
        return self._put(f'issue/{issue_key}', json={'fields': {field_id: value}})

    def create_resolution(self, name, description=''):
        return self._post('resolution', json={'name': name, 'description': description})

    def create_issue(self, project_key, summary, description='', issue_type='Task', epic_link=None):
        fields = {
            'project': {'key': project_key},
            'summary': summary,
            'issuetype': {'name': issue_type},
            'description': {
                'type': 'doc',
                'version': 1,
                'content': [{
                    'type': 'paragraph',
                    'content': [{'type': 'text', 'text': description}],
                }],
            },
        }
        if epic_link:
            fields['customfield_10014'] = epic_link
        data = self._post('issue', json={'fields': fields})
        return {
            'key': data['key'],
            'url': f"{self.base_url}/browse/{data['key']}",
        }

    def create_epic(self, project_key, summary, description=''):
        return self.create_issue(project_key, summary, description, issue_type='Epic')

    def get_projects(self):
        data = self._get('project/search', {'maxResults': 100})
        return data.get('values', [])

    def get_epic_task_progress(self):
        """Returns {epic_key: {'total': n, 'closed': n}} for every epic that has child issues."""
        data = self._get('search/jql', {
            'jql': '"Epic Link" is not EMPTY',
            'maxResults': 500,
            'fields': 'customfield_10014,status',
        })
        progress = {}
        for issue in data.get('issues', []):
            epic_key = issue['fields'].get('customfield_10014')
            if not epic_key:
                continue
            bucket = progress.setdefault(epic_key, {'total': 0, 'closed': 0})
            bucket['total'] += 1
            if issue['fields']['status']['name'] == 'Closed':
                bucket['closed'] += 1
        return progress

    def get_epics(self, jql=None, project_key=None):
        if not jql:
            jql = 'issuetype = Epic ORDER BY created DESC'
            if project_key:
                jql = f'project = {project_key} AND {jql}'
        params = {
            'jql': jql,
            'maxResults': 200,
            'fields': 'summary,description,status,project,assignee,duedate,priority,customfield_10076,customfield_10109,customfield_10015,issuelinks',
        }
        data = self._get('search/jql', params)
        epics = []
        for issue in data.get('issues', []):
            fields = issue['fields']
            status_name = fields.get('status', {}).get('name', 'To Do')
            epics.append({
                'key': issue['key'],
                'name': fields.get('summary', ''),
                'description': _extract_text(fields.get('description')),
                'status': JIRA_STATUS_MAP.get(status_name, 'active'),
                'jira_status': status_name,
                'project_key': fields.get('project', {}).get('key', ''),
                'project_name': fields.get('project', {}).get('name', ''),
                'assignee': (fields.get('assignee') or {}).get('displayName'),
                'owner': (fields.get('customfield_10076') or {}).get('value'),
                'qa_lead': (fields.get('customfield_10109') or {}).get('value'),
                'depends_on': _extract_depends_on(fields.get('issuelinks', [])),
                'start_date': fields.get('customfield_10015'),
                'due_date': fields.get('duedate'),
                'url': f"{self.base_url}/browse/{issue['key']}",
            })
        return epics


def _extract_depends_on(issuelinks):
    depends_on = []
    for link in issuelinks:
        if link.get('type', {}).get('name') != 'Blocks':
            continue
        blocker = link.get('outwardIssue')
        if blocker:
            depends_on.append(blocker['key'])
    return depends_on


def _extract_text(doc):
    if not doc:
        return ''
    if isinstance(doc, str):
        return doc
    parts = []
    for block in doc.get('content', []):
        for inline in block.get('content', []):
            if inline.get('type') == 'text':
                parts.append(inline.get('text', ''))
    return ' '.join(parts)[:500]
