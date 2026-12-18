"""Copy the old school-style structure into the college model (US-34, ADR-0001).

Mapping, per college:
- Each **class group** becomes a **section** and a **course offering** (the
  offering keeps the class group's course and term and teaches that section).
- Sections need a batch and a programme: every college gets one legacy
  programme ("Unassigned programme", ``is_legacy``) with one batch per old
  grade level used by its class groups (plus "Unassigned year" for class groups
  without one). Admins re-file them in the new screens (US-28/US-30).
- Each **enrolment** becomes a **course registration** with the same student,
  status and dates; each **teacher assignment** becomes **offering faculty**.
- Each exam aimed at a class group points at that group's offering.
- Each student with an active enrolment gets a **student profile** (marked
  ``legacy_derived`` until an admin edits it).

``sync`` is idempotent and re-runnable: rows are matched on their ``legacy_*``
source id, updated in place, and legacy-derived rows whose source has gone are
removed. Old tables are only read, never changed. It uses table reflection
rather than the ORM so migrations that call it do not depend on later model
changes; it works on a plain synchronous SQLAlchemy connection (Alembic's
``op.get_bind()`` or ``AsyncConnection.run_sync``).
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import sqlalchemy as sa
from sqlalchemy.engine import Connection

LEGACY_PROGRAMME_CODE = "_LEGACY"
LEGACY_PROGRAMME_NAME = "Unassigned programme"
UNASSIGNED_YEAR = "Unassigned year"

_TABLES = (
    "class_groups", "grade_levels", "enrollments", "teacher_assignments", "exams",
    "programmes", "batches", "sections", "course_offerings", "offering_sections",
    "offering_faculty", "course_registrations", "student_profiles",
)


def _tables(conn: Connection) -> dict[str, sa.Table]:
    md = sa.MetaData()
    with warnings.catch_warnings():
        # Expression indexes (e.g. uq_course_code_regulation) are not needed here.
        warnings.filterwarnings("ignore", message="Skipped unsupported reflection of expression-based index")
        md.reflect(bind=conn, only=_TABLES)
    return md.tables


@dataclass
class SyncResult:
    created: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    removed: dict[str, int] = field(default_factory=dict)

    def bump(self, kind: str, table: str, n: int = 1) -> None:
        bucket = getattr(self, kind)
        bucket[table] = bucket.get(table, 0) + n


def sync(conn: Connection) -> SyncResult:
    """Bring the college tables in line with the old ones. Safe to run again."""
    t = _tables(conn)
    r = SyncResult()
    cg_t, gl_t = t["class_groups"], t["grade_levels"]
    prog_t, batch_t, sec_t = t["programmes"], t["batches"], t["sections"]
    off_t, offsec_t, fac_t = t["course_offerings"], t["offering_sections"], t["offering_faculty"]
    reg_t, prof_t = t["course_registrations"], t["student_profiles"]
    enr_t, ta_t, exam_t = t["enrollments"], t["teacher_assignments"], t["exams"]

    class_groups = conn.execute(sa.select(cg_t)).mappings().all()
    grade_names = {g.id: g.name for g in conn.execute(sa.select(gl_t.c.id, gl_t.c.name))}
    cg_ids = {cg.id for cg in class_groups}

    # --- programmes and batches (one legacy programme per college) ----------
    legacy_prog: dict[int, int] = {
        row.institution_id: row.id
        for row in conn.execute(
            sa.select(prog_t.c.id, prog_t.c.institution_id).where(prog_t.c.is_legacy.is_(True))
        )
    }
    for inst_id in sorted({cg.institution_id for cg in class_groups} - set(legacy_prog)):
        legacy_prog[inst_id] = conn.execute(
            prog_t.insert().values(
                institution_id=inst_id, department_id=None, name=LEGACY_PROGRAMME_NAME,
                code=LEGACY_PROGRAMME_CODE, level="legacy", semesters=1,
                regulation=None, is_legacy=True,
            )
        ).inserted_primary_key[0]
        r.bump("created", "programmes")

    batches: dict[tuple[int, int | None], int] = {
        (b.programme_id, b.legacy_grade_level_id): b.id
        for b in conn.execute(
            sa.select(batch_t.c.id, batch_t.c.programme_id, batch_t.c.legacy_grade_level_id)
            .where(batch_t.c.programme_id.in_(list(legacy_prog.values()) or [-1]))
        )
    }

    def batch_for(inst_id: int, grade_level_id: int | None) -> int:
        prog_id = legacy_prog[inst_id]
        key = (prog_id, grade_level_id)
        if key not in batches:
            name = grade_names.get(grade_level_id, UNASSIGNED_YEAR) if grade_level_id else UNASSIGNED_YEAR
            batches[key] = conn.execute(
                batch_t.insert().values(
                    institution_id=inst_id, programme_id=prog_id, name=name[:64],
                    legacy_grade_level_id=grade_level_id,
                )
            ).inserted_primary_key[0]
            r.bump("created", "batches")
        return batches[key]

    # --- sections and offerings: one of each per class group ----------------
    sections = {
        s.legacy_class_group_id: s
        for s in conn.execute(
            sa.select(sec_t).where(sec_t.c.legacy_class_group_id.is_not(None))
        ).mappings()
    }
    offerings = {
        o.legacy_class_group_id: o
        for o in conn.execute(
            sa.select(off_t).where(off_t.c.legacy_class_group_id.is_not(None))
        ).mappings()
    }
    section_of: dict[int, int] = {}
    offering_of: dict[int, int] = {}
    for cg in class_groups:
        batch_id = batch_for(cg.institution_id, cg.grade_level_id)
        sec = sections.get(cg.id)
        if sec is None:
            section_of[cg.id] = conn.execute(
                sec_t.insert().values(
                    institution_id=cg.institution_id, batch_id=batch_id,
                    name=cg.name, legacy_class_group_id=cg.id,
                )
            ).inserted_primary_key[0]
            r.bump("created", "sections")
        else:
            section_of[cg.id] = sec.id
            if (sec.batch_id, sec.name) != (batch_id, cg.name):
                conn.execute(
                    sec_t.update().where(sec_t.c.id == sec.id)
                    .values(batch_id=batch_id, name=cg.name)
                )
                r.bump("updated", "sections")

        off = offerings.get(cg.id)
        values = {"course_id": cg.course_id, "term_id": cg.term_id, "name": cg.name}
        if off is None:
            offering_of[cg.id] = conn.execute(
                off_t.insert().values(
                    institution_id=cg.institution_id, legacy_class_group_id=cg.id, **values
                )
            ).inserted_primary_key[0]
            r.bump("created", "course_offerings")
        else:
            offering_of[cg.id] = off.id
            if any(off[k] != v for k, v in values.items()):
                conn.execute(off_t.update().where(off_t.c.id == off.id).values(**values))
                r.bump("updated", "course_offerings")

    existing_links = {
        (row.offering_id, row.section_id)
        for row in conn.execute(sa.select(offsec_t.c.offering_id, offsec_t.c.section_id))
    }
    for cg_id, off_id in offering_of.items():
        if (off_id, section_of[cg_id]) not in existing_links:
            conn.execute(offsec_t.insert().values(offering_id=off_id, section_id=section_of[cg_id]))
            r.bump("created", "offering_sections")

    # --- faculty from teacher assignments -----------------------------------
    assignments = conn.execute(sa.select(ta_t)).mappings().all()
    faculty = {
        f.legacy_assignment_id: f
        for f in conn.execute(
            sa.select(fac_t).where(fac_t.c.legacy_assignment_id.is_not(None))
        ).mappings()
    }
    for a in assignments:
        off_id = offering_of[a.class_group_id]
        f = faculty.get(a.id)
        if f is None:
            clash = conn.execute(
                sa.select(fac_t.c.id).where(
                    fac_t.c.offering_id == off_id, fac_t.c.user_id == a.teacher_user_id
                )
            ).first()
            if clash is None:  # an admin may already have added this person
                conn.execute(fac_t.insert().values(
                    institution_id=a.institution_id, offering_id=off_id,
                    user_id=a.teacher_user_id, legacy_assignment_id=a.id,
                ))
                r.bump("created", "offering_faculty")
        elif (f.offering_id, f.user_id) != (off_id, a.teacher_user_id):
            conn.execute(fac_t.update().where(fac_t.c.id == f.id)
                         .values(offering_id=off_id, user_id=a.teacher_user_id))
            r.bump("updated", "offering_faculty")
    gone = set(faculty) - {a.id for a in assignments}
    if gone:
        conn.execute(fac_t.delete().where(fac_t.c.legacy_assignment_id.in_(gone)))
        r.bump("removed", "offering_faculty", len(gone))

    # --- registrations from enrolments --------------------------------------
    enrollments = conn.execute(sa.select(enr_t)).mappings().all()
    regs = {
        g.legacy_enrollment_id: g
        for g in conn.execute(
            sa.select(reg_t).where(reg_t.c.legacy_enrollment_id.is_not(None))
        ).mappings()
    }
    new_regs = []
    for e in enrollments:
        values = {
            "offering_id": offering_of[e.class_group_id], "student_user_id": e.student_user_id,
            "status": e.status, "ended_at": e.ended_at,
        }
        g = regs.get(e.id)
        if g is None:
            new_regs.append({
                "institution_id": e.institution_id, "legacy_enrollment_id": e.id,
                "created_at": e.created_at, **values,
            })
        elif any(g[k] != v for k, v in values.items()):
            conn.execute(reg_t.update().where(reg_t.c.id == g.id).values(**values))
            r.bump("updated", "course_registrations")
    if new_regs:
        conn.execute(reg_t.insert(), new_regs)
        r.bump("created", "course_registrations", len(new_regs))
    gone = set(regs) - {e.id for e in enrollments}
    if gone:
        conn.execute(reg_t.delete().where(reg_t.c.legacy_enrollment_id.in_(gone)))
        r.bump("removed", "course_registrations", len(gone))

    # --- exams point at the class group's offering --------------------------
    legacy_offering_ids = set(offering_of.values())
    for ex in conn.execute(
        sa.select(exam_t.c.id, exam_t.c.class_group_id, exam_t.c.course_offering_id)
        .where(exam_t.c.class_group_id.is_not(None))
    ):
        target = offering_of.get(ex.class_group_id)
        # Never override an offering an admin chose in the new model.
        if target and ex.course_offering_id != target and (
            ex.course_offering_id is None or ex.course_offering_id in legacy_offering_ids
        ):
            conn.execute(exam_t.update().where(exam_t.c.id == ex.id)
                         .values(course_offering_id=target))
            r.bump("updated", "exams")

    # --- student profiles from the latest active enrolment ------------------
    sec_batch = {
        s.id: s.batch_id for s in conn.execute(sa.select(sec_t.c.id, sec_t.c.batch_id))
    }
    batch_prog = {
        b.id: b.programme_id for b in conn.execute(sa.select(batch_t.c.id, batch_t.c.programme_id))
    }
    latest: dict[tuple[int, int], dict] = {}
    for e in sorted(enrollments, key=lambda e: (e.created_at, e.id)):
        if e.status == "active":
            latest[(e.institution_id, e.student_user_id)] = e
    profiles = {
        (p.institution_id, p.user_id): p
        for p in conn.execute(sa.select(prof_t)).mappings()
    }
    for (inst_id, user_id), e in latest.items():
        sec_id = section_of[e.class_group_id]
        values = {
            "section_id": sec_id, "batch_id": sec_batch[sec_id],
            "programme_id": batch_prog[sec_batch[sec_id]],
        }
        p = profiles.get((inst_id, user_id))
        if p is None:
            conn.execute(prof_t.insert().values(
                institution_id=inst_id, user_id=user_id, current_semester=None,
                legacy_derived=True, **values,
            ))
            r.bump("created", "student_profiles")
        elif p.legacy_derived and any(p[k] != v for k, v in values.items()):
            conn.execute(prof_t.update().where(prof_t.c.id == p.id).values(**values))
            r.bump("updated", "student_profiles")

    # --- class groups deleted since the last run ----------------------------
    gone_offerings = set(offerings) - cg_ids
    if gone_offerings:
        conn.execute(off_t.delete().where(off_t.c.legacy_class_group_id.in_(gone_offerings)))
        r.bump("removed", "course_offerings", len(gone_offerings))
    gone_sections = set(sections) - cg_ids
    if gone_sections:
        conn.execute(sec_t.delete().where(sec_t.c.legacy_class_group_id.in_(gone_sections)))
        r.bump("removed", "sections", len(gone_sections))
    return r


def verify(conn: Connection) -> tuple[dict[str, int], list[str]]:
    """Check that the college tables hold everything the old tables hold.

    Returns (counts, problems). ``problems`` is empty when nothing was lost:
    every class group has its section and offering, every enrolment its
    registration (same student, status and dates), every teacher assignment
    its faculty row, every student with an active enrolment a profile, and
    every class-group exam reaches exactly the same active students.
    """
    t = _tables(conn)
    problems: list[str] = []
    sec_t, off_t, offsec_t = t["sections"], t["course_offerings"], t["offering_sections"]
    reg_t, fac_t, prof_t = t["course_registrations"], t["offering_faculty"], t["student_profiles"]
    cg_t, enr_t, ta_t, exam_t = t["class_groups"], t["enrollments"], t["teacher_assignments"], t["exams"]

    def count(table: sa.Table) -> int:
        return conn.execute(sa.select(sa.func.count()).select_from(table)).scalar_one()

    counts = {name: count(t[name]) for name in (
        "class_groups", "enrollments", "teacher_assignments", "sections", "course_offerings",
        "course_registrations", "offering_faculty", "student_profiles",
    )}
    counts["exams_with_class_group"] = conn.execute(
        sa.select(sa.func.count()).select_from(exam_t).where(exam_t.c.class_group_id.is_not(None))
    ).scalar_one()

    section_of = {s.legacy_class_group_id: s.id for s in conn.execute(
        sa.select(sec_t.c.id, sec_t.c.legacy_class_group_id))}
    offering_of = {o.legacy_class_group_id: o for o in conn.execute(sa.select(off_t)).mappings()}
    links = {(row.offering_id, row.section_id) for row in conn.execute(sa.select(offsec_t))}
    for cg in conn.execute(sa.select(cg_t)).mappings():
        off = offering_of.get(cg.id)
        if cg.id not in section_of:
            problems.append(f"class group {cg.id}: no section")
        if off is None:
            problems.append(f"class group {cg.id}: no course offering")
        elif (off.course_id, off.term_id) != (cg.course_id, cg.term_id):
            problems.append(f"class group {cg.id}: offering course/term differ")
        elif (off.id, section_of.get(cg.id)) not in links:
            problems.append(f"class group {cg.id}: offering does not teach its section")

    regs = {g.legacy_enrollment_id: g for g in conn.execute(sa.select(reg_t)).mappings()}
    active_old: dict[int, set[int]] = {}
    for e in conn.execute(sa.select(enr_t)).mappings():
        if e.status == "active":
            active_old.setdefault(e.class_group_id, set()).add(e.student_user_id)
        g = regs.get(e.id)
        off = offering_of.get(e.class_group_id)
        if g is None:
            problems.append(f"enrolment {e.id}: no registration")
        elif off is None or (g.offering_id, g.student_user_id, g.status, g.created_at, g.ended_at) != (
            off.id, e.student_user_id, e.status, e.created_at, e.ended_at,
        ):
            problems.append(f"enrolment {e.id}: registration differs")

    faculty = {f.legacy_assignment_id for f in conn.execute(sa.select(fac_t.c.legacy_assignment_id))}
    fac_pairs = {(f.offering_id, f.user_id) for f in conn.execute(sa.select(fac_t))}
    for a in conn.execute(sa.select(ta_t)).mappings():
        off = offering_of.get(a.class_group_id)
        if a.id not in faculty and (off is None or (off.id, a.teacher_user_id) not in fac_pairs):
            problems.append(f"teacher assignment {a.id}: no offering faculty")

    profiles = {(p.institution_id, p.user_id) for p in conn.execute(
        sa.select(prof_t.c.institution_id, prof_t.c.user_id))}
    for e in conn.execute(sa.select(enr_t).where(enr_t.c.status == "active")).mappings():
        if (e.institution_id, e.student_user_id) not in profiles:
            problems.append(f"student {e.student_user_id}: no student profile")

    active_new: dict[int, set[int]] = {}
    for g in conn.execute(sa.select(reg_t).where(reg_t.c.status == "active")).mappings():
        active_new.setdefault(g.offering_id, set()).add(g.student_user_id)
    for ex in conn.execute(
        sa.select(exam_t.c.id, exam_t.c.class_group_id, exam_t.c.course_offering_id)
        .where(exam_t.c.class_group_id.is_not(None))
    ):
        off = offering_of.get(ex.class_group_id)
        if off is None or ex.course_offering_id != off.id:
            problems.append(f"exam {ex.id}: not linked to its class group's offering")
        elif active_old.get(ex.class_group_id, set()) != active_new.get(off.id, set()):
            problems.append(f"exam {ex.id}: eligible students differ")
    return counts, sorted(set(problems))
