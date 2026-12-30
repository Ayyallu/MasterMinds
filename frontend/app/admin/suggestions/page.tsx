"use client";

import { useMe } from "@/components/SessionProvider";
import { CollegeSuggestions, PlatformSuggestions } from "@/components/Suggestions";

export default function SuggestionsPage() {
  return useMe().is_super_admin ? <PlatformSuggestions /> : <CollegeSuggestions />;
}
