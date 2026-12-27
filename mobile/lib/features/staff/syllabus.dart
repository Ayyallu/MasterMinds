import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import 'staff.dart';

typedef SyllabusSection = ({int id, String label, int chars, String preview});

class Syllabus {
  Syllabus.fromJson(Map<String, Object?> j)
    : id = j['id']! as int,
      title = j['title']! as String,
      filename = j['filename'] as String? ?? '',
      bytes = j['size_bytes'] as int? ?? 0,
      pages = j['page_count'] as int?,
      isReadable = j['text_status'] == 'ready',
      questions = j['questions'] as int? ?? 0,
      isShared = j['shared_with_students'] as bool? ?? false,
      chars = j['total_chars'] as int? ?? 0,
      sections = [
        for (final s in (j['sections'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
          (
            id: s['id']! as int,
            label: s['label']! as String,
            chars: s['char_count']! as int,
            preview: s['preview'] as String? ?? '',
          ),
      ];

  final int id;
  final String title;
  final String filename;
  final int bytes;
  final int? pages;

  /// False for a scan: the AI and the chatbot cannot use it.
  final bool isReadable;
  final int questions;
  final bool isShared;
  final int chars;
  final List<SyllabusSection> sections;
}

/// The syllabus of a course. [maxChars] is what one AI request may send.
typedef SyllabusList = ({bool canManage, int maxChars, int maxBytes, List<Syllabus> documents});

typedef CourseKey = ({Staff staff, int courseId});

String coursePath(CourseKey key) => '/institutions/${key.staff.collegeId}/courses/${key.courseId}';

final syllabusProvider = FutureProvider.autoDispose.family<SyllabusList, CourseKey>(
  (ref, key) async => readJson(
    await ref.read(sessionApiProvider).get('${coursePath(key)}/syllabus'),
    (j) => (
      canManage: j['can_manage'] as bool? ?? false,
      maxChars: j['max_chars']! as int,
      maxBytes: j['max_bytes'] as int? ?? 0,
      documents: [
        for (final d in j['documents']! as List<Object?>) Syllabus.fromJson(d! as Map<String, Object?>),
      ],
    ),
  ),
);
