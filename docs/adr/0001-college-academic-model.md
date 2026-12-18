# ADR-0001: College academic model

## Status
Proposed (2026-12-18). Stories US-28 to US-35.

## Context
MasterMinds targets colleges and universities, not schools. Today the model is
school-shaped: academic year → term → grade level → department → course →
class group. Each exam targets **one** class group, and enrolment is one class
group per student. Colleges organise by department → programme → semester,
students by batch and section, and teaching by course offerings that span
sections. Electives mix students from several sections.

## Decision
- Tenant stays **one college** (assumption A1). Add `university_id` later if
  affiliated colleges are needed; nothing below prevents it.
- New tables:
  - `programmes`: department, level, semesters, regulation.
  - `programme_courses`: course ↔ programme semester, so one course can sit in several programmes.
  - `batches` and `sections`.
  - `course_offerings`: course × term × faculty, linked to sections.
  - `course_registrations`: student × offering.
- Students get `roll_number`, programme, batch, section and current semester.
- Exams target a **course offering**. Eligibility = an active registration in
  the offering, replacing the class-group enrolment check.
- New exam fields: `exam_type` and `weightage`. A department-scoped **HoD** role
  is checked in `dependencies.py`, alongside the tenant scope.
- Migrate, never drop:
  - Each class group becomes a section.
  - Each enrolment becomes a registration.
  - Each class-group exam becomes an exam on a generated offering.
  - Old tables stay read-only for one release, then go in a later migration.

## Alternatives considered
- **Rename only:** call grade levels "semesters" and class groups "sections".
  This is cheap, but electives and cross-section exams stay impossible, and
  COs, credits and internal marks have nowhere to live.
- **Generic tree:** a free-form "org unit" tree. It is flexible, but every
  query and every screen becomes generic, and validation gets weak.

## Consequences
- Positive:
  - Matches how colleges work.
  - Solves multi-section exams (old US-16).
  - Provides homes for CO mapping and internal marks.
- Negative:
  - The largest migration so far.
  - Eligibility, reports and teacher scope all change, so a full regression
    run (backend tests, browser tests, `qa/api_e2e.py`) is required.
- Risk: data mapping errors. Mitigate by rehearsing on a copy of staging
  (US-34) and comparing row counts and results before and after.
