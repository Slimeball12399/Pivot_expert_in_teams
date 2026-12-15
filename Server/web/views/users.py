"""The trainer's Users page and its actions: the users table (speakers and
invites, with search and filters), the invite dialog with its email
suggestions, and resending or cancelling an invite. Also one speaker's page
and its progress as JSON.

The speaker columns (sessions, last session, speech and stability scores
and the trend tag) come from ProgressService, for the whole page at once.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from accounts.models import User, UserInvite
from accounts.services.invites import (
    HAS_TRAINER,
    USER_FILTERS,
    create_invite,
    get_users,
    revoke_invite,
    suggest_invite_emails,
)
from accounts.services.users import get_speaker
from core.services.GraphsService import get_progress_graph
from core.services.ProgressService import (
    DEFAULT_PER,
    DEFAULT_PERIOD,
    get_progress,
    get_speaker_summary,
    get_speakers_summary,
)
from core.services.SessionsService import get_speaker_sessions

from ..decorators import role_required
from ..forms import ProgressForm
from ..pagination import paginate

# The status values of the filter menu are the keys of USER_FILTERS.
STATUS_OPTIONS = [
    {"value": "all", "label": "All"},
    {"value": "active", "label": "Active"},
    {"value": "speakers", "label": "Speakers"},
    {"value": "invites", "label": "Invites"},
    {"value": "inactive", "label": "Inactive"},
]
DEFAULT_STATUS = "speakers"
# Most speakers invite_suggestions returns with own=1 (new session dialog).
OWN_SUGGEST_LIMIT = 5


def filter_groups(status):
    """The filter menu: groups of tags. "multiple": False means one tag per
    group. The group name is also the query parameter (?status=speakers)."""
    return [
        {"name": "status", "label": "Status", "multiple": False,
         "options": STATUS_OPTIONS, "selected": [status]},
    ]


@role_required(User.Role.ADMIN)
def user_list(request):
    """Users page: the trainer's numbers, search (?q=), filters (?status=,
    default "speakers", which also switches to the speaker columns), the
    users table and the invite dialog."""
    trainer = request.user.admin_profile
    status = request.GET.get("status", DEFAULT_STATUS)
    if status not in USER_FILTERS:
        status = DEFAULT_STATUS
    query = request.GET.get("q", "").strip()

    page, querystring = paginate(request, get_users(trainer, status, query))
    rows = list(page)
    # The speaker columns of the page's rows, all speakers in a few queries:
    # what the data cards of their page show, and the tag from their last
    # 4 weeks.
    speaker_ids = [row.id for row in rows if row.kind == "speaker"]
    summaries = get_speakers_summary(speaker_ids, trainer=trainer)
    for row in rows:
        if row.kind != "speaker":
            continue
        overview = summaries[row.id]["overview"]
        row.sessions = overview["sessions"]["finished"]
        row.last_session = overview["last_session"]["started_at"] if overview["last_session"] else None
        row.speech, row.speech_change = overview["speech"]["score"], overview["speech"]["change"]
        row.stability, row.stability_change = overview["stability"]["score"], overview["stability"]["change"]
        row.trend = summaries[row.id]["trend"]["status"]

    return render(request, "web/users.html", {
        "speaker_count": get_users(trainer, "speakers").count(),
        "sessions_this_week": 0,  # until there are sessions
        "status": status,
        "query": query,
        "filter_groups": filter_groups(status),
        "rows": rows,
        "page": page,
        "querystring": querystring,
        "layout": "speakers" if status == "speakers" else "mixed",
    })


@role_required(User.Role.ADMIN)
def user_detail(request, user_id):
    """One speaker's page: the profile card (get_speaker), the data cards
    (get_speaker_summary, this week), the progress graph and the detailed
    measures (get_progress with its defaults; the page's script asks
    user_progress for another range), and at the bottom their sessions
    (get_speaker_sessions), with Show all, the Sessions page searched by
    their email. All of it only for this trainer's sessions. Anyone who isn't
    the trainer's speaker is a 404."""
    trainer = request.user.admin_profile
    try:
        speaker = get_speaker(trainer, user_id)
    except ValidationError:
        raise Http404
    sessions = get_speaker_sessions(trainer, speaker.id)
    for row in sessions:
        # Until there are session scores: the score columns stay empty.
        row.speech = row.stability = None
    progress = get_progress(speaker.id, trainer=trainer)
    return render(request, "web/user.html", {
        "speaker": speaker,
        "overview": get_speaker_summary(speaker.id, trainer=trainer)["overview"],
        "progress_data": {"progress": progress, "graph": get_progress_graph(progress)},
        "sessions": sessions,
        "show_all_url": f"{reverse('web:sessions')}?{urlencode({'q': speaker.email})}",
    })


@role_required(User.Role.ADMIN)
def user_progress(request, user_id):
    """The progress of one of the trainer's speakers as JSON, for the range
    controls on their page: {"progress": get_progress(), "graph":
    get_progress_graph()}. Query: ?per=week|session and ?period=4w|8w|6m|all,
    or ?start=&end= (YYYY-MM-DD), any left out takes its default. 400
    {"errors": {field: [...]}} for a bad value or an end before the start;
    404 for anyone who isn't the trainer's speaker."""
    trainer = request.user.admin_profile
    try:
        speaker = get_speaker(trainer, user_id)
    except ValidationError:
        raise Http404
    form = ProgressForm(request.GET)
    if not form.is_valid():
        return JsonResponse({"errors": {
            name: [error["message"] for error in errors]
            for name, errors in form.errors.get_json_data().items()
        }}, status=400)
    try:
        progress = get_progress(
            speaker.id, form.cleaned_data["per"] or DEFAULT_PER,
            form.cleaned_data["period"] or DEFAULT_PERIOD,
            form.cleaned_data["start"], form.cleaned_data["end"], trainer)
    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=400)
    return JsonResponse({"progress": progress, "graph": get_progress_graph(progress)})


@role_required(User.Role.ADMIN)
def invite_suggestions(request):
    """Emails for the invite dialog's dropdown, as JSON:
    {"suggestions": [{"email": ..., "already_linked": true, "already_invited": false}, ...]}.
    suggest_invite_emails() decides what is shown (from 3 characters, start
    of the email, at most 5): already_linked marks the trainer's own speakers,
    already_invited the emails with an open invite from them.

    With own=1 (the new session dialog): only the trainer's own speakers, from
    get_users() (name or email, any part; only active accounts), at most
    OWN_SUGGEST_LIMIT, as {"suggestions": [{"id": ..., "first_name": ...,
    "last_name": ..., "email": ...}]}; id is the speaker's user id, what
    create_session() takes. The dialog asks from 2 characters."""
    query = request.GET.get("q", "")
    trainer = request.user.admin_profile
    if request.GET.get("own") == "1":
        rows = get_users(trainer, "speakers", query)[:OWN_SUGGEST_LIMIT]
        return JsonResponse({"suggestions": [
            {"id": row.id, "first_name": row.first_name,
                "last_name": row.last_name, "email": row.email}
            for row in rows
        ]})
    return JsonResponse({
        "suggestions": suggest_invite_emails(trainer, query),
    })


@require_POST
@role_required(User.Role.ADMIN)
def invite_create(request):
    """Send invite, from the invite dialog (its script posts the form).

    201 {"message": ...}: sent; the message also waits as a toast for the
    reload that shows the new row. 400 {"errors": {"email": [...]}}: shown
    under the email field, and the dialog stays open. 409 {"confirm": ...}:
    the speaker already trains with another trainer; nothing is sent, the
    dialog shows the warning and the next Send posts replace_confirmed=1."""
    email = request.POST.get("email", "").strip()
    replace_confirmed = request.POST.get("replace_confirmed") == "1"
    try:
        validate_email(email)
    except ValidationError:
        return JsonResponse({"errors": {"email": ["Enter a valid email address."]}}, status=400)
    try:
        invite, _ = create_invite(
            request.user.admin_profile, email, replace_confirmed)
    except ValidationError as error:
        # A field error (from a dict) has no code.
        if getattr(error, "code", None) == HAS_TRAINER:
            return JsonResponse({"confirm": error.messages[0]}, status=409)
        return JsonResponse({"errors": error.message_dict}, status=400)
    message = f"Invite sent to {invite.email}."
    messages.success(request, message)
    return JsonResponse({"message": message}, status=201)


@require_POST
@role_required(User.Role.ADMIN)
def invite_resend(request, invite_id):
    """Resend from a table row: a new invite to the same email (create_invite
    closes the older open one). Back to the page it came from (?next=)."""
    trainer = request.user.admin_profile
    invite = UserInvite.objects.filter(
        pk=invite_id, invited_by=trainer).first()
    if invite is None:
        raise Http404
    try:
        # Confirmed already: the trainer saw any "already trains with" warning
        # when they first sent it.
        create_invite(trainer, invite.email, True)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, f"Invite sent again to {invite.email}.")
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}):
        next_url = reverse("web:users")
    return redirect(next_url)


@require_POST
@role_required(User.Role.ADMIN)
def invite_cancel(request, invite_id):
    """Cancel from a table row (revoke_invite). Back to the page it came from (?next=)."""
    try:
        invite = revoke_invite(request.user, invite_id)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, f"Invite to {invite.email} cancelled.")
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}):
        next_url = reverse("web:users")
    return redirect(next_url)
