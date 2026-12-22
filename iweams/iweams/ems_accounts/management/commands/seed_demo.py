import secrets
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from ems_accounts.models import Certificate, Course, Event, RegisteredStudent, Trainer, User


class Command(BaseCommand):
    help = "Adds sample accounts and events for trying IWEAMS on your own computer."

    def handle(self, *args, **options):
        if not settings.LOCAL:
            raise CommandError("Sample accounts are for local use only and can't be added to a live site.")
        if User.objects.exists():
            self.stdout.write("Accounts already exist, so no sample data was added.")
            return
        logins = {
            "Main admin": "admin@example.com",
            "Faculty": "faculty@example.com",
            "Student": "student@example.com",
        }
        passwords = {role: f"Try-{secrets.token_hex(4)}-{secrets.token_hex(2)}" for role in logins}
        with transaction.atomic():
            User.objects.create_superuser(logins["Main admin"], passwords["Main admin"], first_name="Main", last_name="Admin")
            faculty = User.objects.create_user(
                logins["Faculty"], passwords["Faculty"], first_name="Demo", last_name="Faculty",
                user_type=User.Type.FACULTY, department="CSE", email_verified=True)
            student = User.objects.create_user(
                logins["Student"], passwords["Student"], first_name="Demo", last_name="Student", roll_no="ABC20CS001",
                department="CSE", semester=6, email_verified=True)
            others = [
                User.objects.create_user(f"student{n}@example.com", None, first_name=f"Sample {n}", last_name="Student",
                                         roll_no=f"ABC20EC00{n}", department="ECE", semester=4, email_verified=True)
                for n in range(1, 5)
            ]
            self.add_events(faculty, student, others)
            Course.objects.bulk_create([
                Course(name="B.Tech Computer Science & Engineering", department="CSE", description="Programming, algorithms, databases, networks and software engineering."),
                Course(name="B.Tech Electronics & Communication", department="ECE", description="Circuits, signals, embedded systems and communication networks."),
                Course(name="B.Tech Mechanical Engineering", department="ME", description="Design, thermal engineering, manufacturing and materials."),
                Course(name="B.Tech Civil Engineering", department="CE", description="Structures, surveying, transport and environmental engineering."),
            ])
            Trainer.objects.bulk_create([
                Trainer(name="Sample trainer 1", subject="Python and web development", department="CSE", about="Replace this with a real trainer in the data admin."),
                Trainer(name="Sample trainer 2", subject="Embedded systems", department="ECE", about="Replace this with a real trainer in the data admin."),
            ])
        lines = [f"{role}: {email}  password: {passwords[role]}" for role, email in logins.items()]
        path = settings.BASE_DIR / "demo-logins.txt"
        path.write_text("Sample logins for this computer only\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
        self.stdout.write(self.style.SUCCESS("Sample data added. Logins are saved in demo-logins.txt"))
        self.stdout.write("\n".join(lines))

    def add_events(self, faculty, student, others):
        today = timezone.localtime().replace(minute=0, second=0, microsecond=0)

        def event(title, category, venue, days, hour, hours, text, **extra):
            starts = (today + timedelta(days=days)).replace(hour=hour)
            return Event.objects.create(title=title, category=category, venue=venue, starts_at=starts,
                                        ends_at=starts + timedelta(hours=hours), description=text, created_by=faculty, **extra)

        python = event("Python workshop", "workshop", "Computer lab 2", 5, 10, 4,
                       "Build a small web app in one morning. Bring a laptop with Python installed.",
                       capacity=40, target_department="CSE", target_semester=6)
        event("Circuit debugging contest", "technical", "Electronics lab", 9, 14, 3,
              "Teams of two race to find the faults in three circuits.", capacity=30, target_department="ECE")
        event("Arts festival", "cultural", "Main auditorium", 16, 9, 9, "Music, dance, drama and mime from every department.")
        event("Inter-department football", "sports", "College ground", 21, 16, 2, "Seven-a-side knockout. One team per department.", capacity=80)
        event("Careers in data engineering", "seminar", "Seminar hall", 28, 11, 2,
              "What the work involves, what to learn first and how to prepare for interviews.", target_department="CSE")
        now = Event.objects.create(title="Project expo", category="technical", venue="Block A foyer", starts_at=timezone.now() - timedelta(hours=1),
                                   ends_at=timezone.now() + timedelta(hours=6), description="Final-year projects on show. Visitors can vote.", created_by=faculty)
        past = event("Java seminar", "seminar", "Seminar hall", -20, 10, 3, "An introduction to modern Java.", target_department="CSE")
        for person in others:
            for item in (python, now, past):
                RegisteredStudent.objects.create(student=person, event=item, attended=item is past)
        RegisteredStudent.objects.create(student=student, event=past, attended=True)
        Certificate.objects.create(student=student, event=past, title=past.title, description="Certificate of participation",
                                   awarded_on=timezone.localdate(past.starts_at), recipient_name=student.get_full_name(),
                                   kind=Certificate.Kind.ISSUED, uploaded_by=faculty)
