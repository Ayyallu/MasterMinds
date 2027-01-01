import 'package:material_ui/material_ui.dart';

/// The one filled colour, the same in both themes.
const brandFill = Color(0xFF4F46E5);

/// A step that is final, such as submitting an exam: ink instead of indigo.
ButtonStyle inkButton(BuildContext context) {
  final scheme = Theme.of(context).colorScheme;
  return FilledButton.styleFrom(backgroundColor: scheme.onSurface, foregroundColor: scheme.surface);
}

/// The website's design tokens (`frontend/app/globals.css`) as a Material
/// theme. Text colours keep at least 4.5:1 contrast in both themes.
ThemeData appTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final soft = dark ? const Color(0xFF2A2C40) : const Color(0xFFEEEEFB);
  final onSoft = dark ? const Color(0xFFC7D2FE) : const Color(0xFF3730A3);
  final scheme = ColorScheme.fromSeed(seedColor: brandFill, brightness: brightness).copyWith(
    primary: dark ? const Color(0xFFA5B4FC) : brandFill,
    onPrimary: dark ? const Color(0xFF0B1020) : Colors.white,
    surface: dark ? const Color(0xFF18191D) : Colors.white,
    onSurface: dark ? const Color(0xFFF3F3F6) : const Color(0xFF16171C),
    onSurfaceVariant: dark ? const Color(0xFFA9ABB6) : const Color(0xFF5F616C),
    // Messages at the bottom of the screen.
    inverseSurface: dark ? const Color(0xFFE6E7EB) : const Color(0xFF24252C),
    onInverseSurface: dark ? const Color(0xFF16171C) : Colors.white,
    // Dialogs, sheets and menus: plain surfaces without a tint.
    surfaceContainerLowest: dark ? const Color(0xFF101114) : Colors.white,
    surfaceContainer: dark ? const Color(0xFF1D1E23) : Colors.white,
    surfaceContainerHigh: dark ? const Color(0xFF1D1E23) : Colors.white,
    surfaceContainerHighest: dark ? const Color(0xFF2C2D34) : const Color(0xFFE8E8EC),
    primaryContainer: soft,
    onPrimaryContainer: onSoft,
    // The chosen half of the day in the time picker, a tonal button, a chosen chip.
    secondaryContainer: soft,
    onSecondaryContainer: onSoft,
    tertiaryContainer: soft,
    onTertiaryContainer: onSoft,
    // Something to notice that is not an error.
    tertiary: dark ? const Color(0xFFFEC84B) : const Color(0xFFB54708),
    surfaceContainerLow: dark ? const Color(0xFF25262C) : const Color(0xFFEFEFF2),
    outline: dark ? const Color(0xFF9093A0) : const Color(0xFF858793),
    outlineVariant: dark ? const Color(0xFF2C2D34) : const Color(0xFFE1E1E6),
    error: dark ? const Color(0xFFFDA29B) : const Color(0xFFB42318),
    errorContainer: dark ? const Color(0xFF38201F) : const Color(0xFFFEF3F2),
    onErrorContainer: dark ? const Color(0xFFFDA29B) : const Color(0xFFB42318),
  );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(10));
  const touch = Size(48, 48);
  final base = ThemeData(colorScheme: scheme);
  TextStyle? strong(TextStyle? style, [double? spacing]) =>
      style?.copyWith(fontWeight: FontWeight.w600, letterSpacing: spacing);
  final text = base.textTheme;
  return base.copyWith(
    textTheme: text.copyWith(
      headlineMedium: strong(text.headlineMedium, -0.4),
      headlineSmall: strong(text.headlineSmall, -0.3),
      titleLarge: strong(text.titleLarge?.copyWith(fontSize: 20), -0.2),
      titleMedium: strong(text.titleMedium, 0),
      titleSmall: strong(text.titleSmall, 0),
      bodyLarge: text.bodyLarge?.copyWith(letterSpacing: 0),
      bodyMedium: text.bodyMedium?.copyWith(letterSpacing: 0),
      bodySmall: text.bodySmall?.copyWith(letterSpacing: 0),
      labelLarge: strong(text.labelLarge?.copyWith(fontSize: 15), 0),
    ),
    appBarTheme: AppBarTheme(
      backgroundColor: scheme.surface,
      foregroundColor: scheme.onSurface,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 0,
      shape: Border(bottom: BorderSide(color: scheme.outlineVariant)),
      titleTextStyle: strong(text.titleLarge?.copyWith(fontSize: 18, color: scheme.onSurface), -0.1),
    ),
    cardTheme: CardThemeData(
      color: scheme.surface,
      elevation: 0,
      margin: EdgeInsets.zero,
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: scheme.outlineVariant),
      ),
    ),
    dialogTheme: DialogThemeData(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      titleTextStyle: strong(text.titleLarge?.copyWith(fontSize: 20, color: scheme.onSurface), -0.2),
    ),
    snackBarTheme: SnackBarThemeData(behavior: SnackBarBehavior.floating, shape: shape),
    scaffoldBackgroundColor: dark ? const Color(0xFF101114) : const Color(0xFFF5F5F7),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: scheme.surface,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
      // Strong enough to be seen as a field (3:1).
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(10),
        borderSide: BorderSide(color: scheme.outline),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(48, 52),
        shape: shape,
        backgroundColor: brandFill,
        foregroundColor: Colors.white,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: touch,
        shape: shape,
        foregroundColor: scheme.onSurface,
        side: BorderSide(color: scheme.outline.withValues(alpha: 0.55)),
      ),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(style: SegmentedButton.styleFrom(shape: shape)),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(minimumSize: touch)),
  );
}
