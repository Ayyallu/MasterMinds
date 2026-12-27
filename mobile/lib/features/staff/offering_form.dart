import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/form_page.dart';
import '../../core/strings.dart';
import '../../core/tick_page.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'courses.dart';
import 'staff.dart';

/// Offers a course in a term, or changes who takes and teaches it (US-91).
class OfferingForm extends ConsumerStatefulWidget {
  const OfferingForm({super.key, required this.session, this.offering});
  final SignedInStaff session;

  /// Null for a new one. Course, term and mode of an old one stay.
  final OfferingDetail? offering;

  @override
  ConsumerState<OfferingForm> createState() => _OfferingFormState();
}

class _OfferingFormState extends ConsumerState<OfferingForm> {
  late final OfferingDetail? _old = widget.offering;
  late final _name = TextEditingController(text: _old?.name ?? '');
  int? _course;
  int? _term;
  bool _elective = false;
  late Set<int> _sections = {for (final (id, _) in _old?.sections ?? const <(int, String)>[]) id};
  late Set<int> _faculty = {for (final (id, _) in _old?.faculty ?? const <(int, String)>[]) id};

  Staff get _staff => widget.session.staff;

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  String? _check() {
    if (_old == null) {
      if (_course == null) return tr('app.chooseThe', {'field': tr('adminCourses.course')});
      if (_term == null) return tr('app.chooseThe', {'field': tr('adminCourses.term')});
    } else if (_name.text.trim().isEmpty) {
      return tr('app.nameRequired');
    }
    return _sections.isEmpty ? tr('adminCourses.chooseAtLeastOneSection') : null;
  }

  Future<void> _send() async {
    final api = ref.read(sessionApiProvider);
    final name = _name.text.trim();
    final who = {'section_ids': _sections.toList(), 'faculty_user_ids': _faculty.toList()};
    final path = '/institutions/${_staff.collegeId}/offerings';
    if (_old case final old?) {
      final answer = await api.put('$path/${old.id}', body: {'name': name, ...who});
      if (!mounted) return;
      showMessage(
        context,
        readJson(
          answer,
          (j) => tr('app.offeringSaved', {'added': '${j['registered']}', 'dropped': '${j['dropped']}'}),
        ),
      );
      Navigator.pop(context);
    } else {
      final answer = await api.post(
        path,
        body: {
          'course_id': _course,
          'term_id': _term,
          'name': name.isEmpty ? null : name,
          'registration_mode': _elective ? 'selected' : 'section',
          ...who,
        },
      );
      if (!mounted) return;
      final (id, message) = readJson(
        answer,
        (j) => (
          j['id']! as int,
          _elective
              ? tr('adminCourses.offeredRegisterTheChosenStudents', {'course_code': '${j['course_code']}'})
              : tr('adminCourses.offeredStudentSRegistered', {
                  'course_code': '${j['course_code']}',
                  'registered_count': '${j['registered_count']}',
                }),
        ),
      );
      showMessage(context, message);
      context.pushReplacement('/staff/courses/$id');
    }
    reloadOfferings(ref, _staff);
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(offeringChoicesProvider(_staff));
    final title = context.tr(_old == null ? 'adminCourses.offerACourse' : 'app.editOffering');
    final choices = state.value;
    if (choices == null) {
      return Scaffold(
        appBar: AppBar(title: Text(title)),
        body: PageList(
          onRefresh: () async => ref.invalidate(offeringChoicesProvider(_staff)),
          children: [
            if (state.error case final error? when !state.isLoading) ...[
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
              FilledButton(
                onPressed: () => ref.invalidate(offeringChoicesProvider(_staff)),
                child: Text(context.tr('app.retry')),
              ),
            ] else
              const PageLoading(),
          ],
        ),
      );
    }
    final elective = _old?.isElective ?? _elective;
    return FormPage(
      title: title,
      confirm: context.tr(_old == null ? 'adminCourses.createOffering' : 'courseOutcomes.save'),
      check: _check,
      send: _send,
      children: [
        if (_old case final old?)
          PageHeading(old.title)
        else ...[
          ChoiceField<int>(
            label: context.tr('adminCourses.course'),
            value: _course,
            options: choices.courses,
            onChanged: (id) => setState(() => _course = id),
          ),
          ChoiceField<int>(
            label: context.tr('adminCourses.term'),
            value: _term,
            options: choices.terms,
            onChanged: (id) => setState(() => _term = id),
          ),
          ChoiceField<bool>(
            label: context.tr('adminCourses.registration'),
            value: _elective,
            options: [
              (false, context.tr('adminCourses.wholeSectionsCoreCourse')),
              (true, context.tr('adminCourses.chosenStudentsElective')),
            ],
            onChanged: (elective) => setState(() => _elective = elective!),
          ),
        ],
        TextField(
          controller: _name,
          maxLength: 255,
          decoration: InputDecoration(
            labelText: context.tr(_old == null ? 'adminCourses.nameOptional' : 'adminCourses.offeringName'),
            helperText: _old == null ? context.tr('adminCourses.defaultsToCodeTitleAnd') : null,
            counterText: '',
          ),
        ),
        TickField(
          label: context.tr(
            elective
                ? 'adminCourses.sectionsStudentsMayComeFrom'
                : 'adminCourses.sectionsAllTheirStudentsAre',
          ),
          items: choices.sections,
          chosen: _sections,
          onChanged: (ids) => setState(() => _sections = ids),
        ),
        TickField(
          label: context.tr('adminCourses.faculty'),
          items: choices.faculty,
          chosen: _faculty,
          onChanged: (ids) => setState(() => _faculty = ids),
        ),
      ],
    );
  }
}
