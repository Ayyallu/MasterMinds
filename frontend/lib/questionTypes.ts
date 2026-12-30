import { tr } from "@/lib/i18n";

export const QUESTION_TYPES = ["single_mcq", "multi_mcq", "true_false", "numerical", "short_answer", "essay"];

export function questionTypeLabel(type: string): string {
  switch (type) {
    case "single_mcq":
      return tr("adminQuestions.singleChoice");
    case "multi_mcq":
      return tr("adminQuestions.multiSelect");
    case "true_false":
      return tr("adminQuestions.trueFalse");
    case "numerical":
      return tr("adminQuestions.numerical");
    case "short_answer":
      return tr("descriptive.shortAnswer");
    default:
      return tr("descriptive.essay");
  }
}
