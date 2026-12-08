"""Create the grader accounts and a demo production. Safe to rerun.

Inputs: SEED_ADMIN_PASSWORD and SEED_MEMBER_PASSWORD in the environment.
Side effects: creates or updates admin@example.com and member@example.com and the
Demo production. An account whose variable is missing keeps the password it has;
a new one gets no usable password. The demo production's script breakdown is
drafted from the script text (never the model) when none of its scenes has been
drafted yet. The member account is cast as its first character when no character
there has an actor. When the production has no rehearsal, one is added a week
ahead for scenes 1 and 2. The member gets one note from the admin account when
they have none.
Run: SEED_ADMIN_PASSWORD=... SEED_MEMBER_PASSWORD=... python manage.py seed
"""
import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from productions import script
from productions.breakdown import draft_from_script
from productions.models import ActorNote, Membership, Production, Rehearsal, Scene

DEMO_SCRIPT = """SCENE 1. A rehearsal room.
MAYA: Places, everyone. We start from the top.
THEO: Do we have the ladder yet?
MAYA: Not until Thursday.

SCENE 2. The empty stage, later.
THEO: The light on stage left keeps flickering.
JUNE: I'll tell the crew before the run.
"""

DEMO_INFO = {
    "tagline": "A backstage comedy about the night everything goes wrong, on cue.",
    "synopsis": (
        "Maya is calling her first show as stage manager when the ladder arrives late, a light flickers on stage left "
        "and the crew is one cue behind. Over one rehearsal night the company learns how a production holds together."
    ),
    "venue": "The Black Box Theatre, 12 Church Street",
}

DEMO_NOTE = "Good energy in scene 1. Take a beat after Theo asks about the ladder before you answer."

ACCOUNTS = [
    ("admin@example.com", "SEED_ADMIN_PASSWORD", True),
    ("member@example.com", "SEED_MEMBER_PASSWORD", False),
]


class Command(BaseCommand):
    help = "Create or update the grader accounts."

    def handle(self, *args, **options):
        User = get_user_model()
        for email, env_var, is_admin in ACCOUNTS:
            user, created = User.objects.get_or_create(username=email, defaults={"email": email})
            password = os.environ.get(env_var)
            if password:
                user.set_password(password)
            elif created:
                user.set_unusable_password()
            user.is_staff = user.is_superuser = is_admin
            user.save()
            self.stdout.write(f"{'created' if created else 'updated'} {email}")
            if not password:
                state = "has no usable password" if created else "keeps its password"
                self.stdout.write(self.style.WARNING(f"{env_var} is not set: {email} {state}"))
        self.seed_demo(User)

    def seed_demo(self, User):
        admin = User.objects.get(username="admin@example.com")
        member = User.objects.get(username="member@example.com")
        production, created = Production.objects.get_or_create(title="Demo production", defaults={"created_by": admin})
        Membership.objects.get_or_create(production=production, user=admin, defaults={"role": "director"})
        Membership.objects.get_or_create(production=production, user=member, defaults={"role": "actor"})
        if created:
            for scene in script.split_scenes(DEMO_SCRIPT):
                Scene.objects.create(production=production, **scene)
        if not production.scenes.filter(drafted_at__isnull=False).exists():
            draft_from_script(production)
        actor = production.memberships.filter(user=member, role="actor").first()
        first_character = production.characters.first()
        if actor and first_character and not production.characters.filter(actor__isnull=False).exists():
            first_character.actor = actor
            first_character.save(update_fields=["actor"])
        if not production.rehearsals.exists():
            starts_at = (timezone.now() + timedelta(days=7)).replace(hour=18, minute=0, second=0, microsecond=0)
            rehearsal = Rehearsal.objects.create(production=production, title="Work-through, scenes 1 and 2", starts_at=starts_at, created_by=admin)
            rehearsal.scenes.set(production.scenes.filter(number__lte=2))
            rehearsal.call()
        if actor and not actor.notes.exists():
            ActorNote.objects.create(actor=actor, author=admin, text=DEMO_NOTE)
        if not production.has_info:
            opening = timezone.localdate() + timedelta(days=30)
            for field, value in {**DEMO_INFO, "opening_date": opening, "closing_date": opening + timedelta(days=3)}.items():
                setattr(production, field, value)
            production.info_updated_at = timezone.now()
            production.info_updated_by = admin
            production.save()
        self.stdout.write(f"{'created' if created else 'kept'} Demo production")
