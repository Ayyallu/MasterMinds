import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import 'questions.dart';

typedef SyllabusSection = ({int id, String label, int chars, String preview});

class Syllabus {
  Syllabus.fromJson(Map<String, Object?> j)
    : id = j['id']! as int,
      title = j['title']! as String,
      chapter = j['chapter_no'] as int?,
      filename = j['filename'] as String? ?? '',
      type = j['content_type'] as String? ?? 'application/octet-stream',
      bytes = j['size_bytes'] as int? ?? 0,
      pages = j['page_count'] as int?,
      isReadable = j['text_status'] == 'ready',
      questions = j['questions'] as int? ?? 0,
      isShared = j['shared_with_students'] as bool? ?? false,
      isOpen = j['readable_by_students'] as bool? ?? false,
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

  /// US-134: the number of a textbook chapter; null for other files.
  final int? chapter;
  final String filename;
  final String type;
  final int bytes;
  final int? pages;

  /// False for a scan: the AI and the chatbot cannot use it.
  final bool isReadable;
  final int questions;
  final bool isShared;

  /// US-126: students of the course may open the file.
  final bool isOpen;
  final int chars;
  final List<SyllabusSection> sections;
}

/// The syllabus of a course. [maxChars] is what one AI request may send.
typedef SyllabusList = ({bool canManage, int maxChars, int maxBytes, List<Syllabus> documents});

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

typedef SectionKey = ({CourseKey course, int documentId, int sectionId});

/// The text of one page or section.
final sectionTextProvider = FutureProvider.autoDispose.family<String, SectionKey>(
  (ref, key) async => readJson(
    await ref
        .read(sessionApiProvider)
        .get('${coursePath(key.course)}/syllabus/${key.documentId}/sections/${key.sectionId}'),
    (j) => j['text']! as String,
  ),
);
