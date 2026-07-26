import json
from datetime import date, datetime, timezone
from flask import render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from app.blueprints.planning import planning_bp
from app.models.test_plan import Initiative, Release
from app.extensions import db


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


@planning_bp.route('/')
@login_required
def index():
    return render_template('planning/index.html')


@planning_bp.route('/initiatives')
@login_required
def initiatives():
    project_filter = request.args.get('project')
    query = Initiative.query.filter_by(org_id=current_user.org_id, is_deleted=False)
    if project_filter:
        query = query.filter(Initiative.jira_epic_key.like(f'{project_filter}-%'))
    all_initiatives = query.order_by(Initiative.created_at.desc()).all()

    projects = db.session.query(
        db.func.substr(Initiative.jira_epic_key, 1,
                       db.func.instr(Initiative.jira_epic_key, '-') - 1)
    ).filter(
        Initiative.org_id == current_user.org_id,
        Initiative.is_deleted == False,
        Initiative.jira_epic_key.isnot(None),
    ).distinct().all()
    project_keys = sorted([p[0] for p in projects if p[0]])

    timeline_data = [
        {
            'key': init.jira_epic_key,
            'name': init.name,
            'project': init.jira_epic_key.split('-')[0] if init.jira_epic_key else None,
            'status': init.jira_status,
            'start_date': init.start_date.isoformat() if init.start_date else None,
            'target_date': init.target_date.isoformat() if init.target_date else None,
            'depends_on': init.depends_on or [],
            'task_total': init.task_total or 0,
            'task_closed': init.task_closed or 0,
            'url': init.jira_url,
        }
        for init in all_initiatives if init.jira_epic_key
    ]

    return render_template(
        'planning/initiatives.html',
        initiatives=all_initiatives,
        project_keys=project_keys,
        active_project=project_filter,
        today=date.today(),
        initiatives_json=json.dumps(timeline_data),
    )


@planning_bp.route('/initiatives/sync-jira', methods=['POST'])
@login_required
def sync_jira_initiatives():
    body = request.get_json(silent=True) or {}
    jql = body.get('jql') or 'issuetype = Epic ORDER BY created DESC'

    try:
        from app.services.integrations.jira_client import JiraClient
        client = JiraClient()
        epics = client.get_epics(jql=jql)
        task_progress = client.get_epic_task_progress()
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

    created = updated = 0
    for epic in epics:
        progress = task_progress.get(epic['key'], {'total': 0, 'closed': 0})
        existing = Initiative.query.filter_by(
            org_id=current_user.org_id,
            jira_epic_key=epic['key'],
            is_deleted=False,
        ).first()

        due = None
        if epic.get('due_date'):
            try:
                due = date.fromisoformat(epic['due_date'])
            except ValueError:
                pass

        if existing:
            existing.name = epic['name']
            existing.description = epic['description']
            existing.status = epic['status']
            existing.jira_url = epic['url']
            existing.jira_owner = epic['owner']
            existing.jira_status = epic['jira_status']
            existing.jira_qa_lead = epic['qa_lead']
            existing.depends_on = epic['depends_on']
            existing.start_date = _parse_date(epic.get('start_date'))
            existing.target_date = due
            existing.task_total = progress['total']
            existing.task_closed = progress['closed']
            updated += 1
        else:
            initiative = Initiative(
                org_id=current_user.org_id,
                name=epic['name'],
                description=epic['description'],
                jira_epic_key=epic['key'],
                jira_url=epic['url'],
                jira_owner=epic['owner'],
                jira_status=epic['jira_status'],
                jira_qa_lead=epic['qa_lead'],
                depends_on=epic['depends_on'],
                start_date=_parse_date(epic.get('start_date')),
                status=epic['status'],
                target_date=due,
                task_total=progress['total'],
                task_closed=progress['closed'],
            )
            db.session.add(initiative)
            created += 1

    db.session.commit()
    return jsonify({'success': True, 'created': created, 'updated': updated, 'total': len(epics)})


@planning_bp.route('/releases')
@login_required
def releases():
    all_releases = Release.query.filter_by(
        org_id=current_user.org_id, is_deleted=False
    ).order_by(Release.target_date.asc()).all()
    return render_template('planning/releases.html', releases=all_releases)
