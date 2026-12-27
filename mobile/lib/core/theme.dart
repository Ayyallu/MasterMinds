import 'package:material_ui/material_ui.dart';

/// The website's design tokens (`frontend/app/globals.css`) as a Material
/// theme. Text colours keep at least 4.5:1 contrast in both themes.
ThemeData appTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final scheme = ColorScheme.fromSeed(seedColor: const Color(0xFF4F46E5), brightness: brightness).copyWith(
    primary: dark ? const Color(0xFFA5B4FC) : const Color(0xFF4F46E5),
    onPrimary: dark ? const Color(0xFF0B1020) : Colors.white,
    surface: dark ? const Color(0xFF12172A) : Colors.white,
    onSurface: dark ? const Color(0xFFF2F4FB) : const Color(0xFF0F1728),
    onSurfaceVariant: dark ? const Color(0xFFA3ACC4) : const Color(0xFF5B6478),
    // Dialogs, sheets and menus: plain surfaces without a tint.
    surfaceContainerLowest: dark ? const Color(0xFF0A0D18) : Colors.white,
    surfaceContainer: dark ? const Color(0xFF172038) : Colors.white,
    surfaceContainerHigh: dark ? const Color(0xFF172038) : Colors.white,
    surfaceContainerHighest: dark ? const Color(0xFF2A3553) : const Color(0xFFE9EDF5),
    primaryContainer: dark ? const Color(0xFF232B52) : const Color(0xFFEEF0FF),
    onPrimaryContainer: dark ? const Color(0xFFC7D2FE) : const Color(0xFF3730A3),
    // The chosen half of the day in the time picker.
    secondaryContainer: dark ? const Color(0xFF232B52) : const Color(0xFFEEF0FF),
    onSecondaryContainer: dark ? const Color(0xFFC7D2FE) : const Color(0xFF3730A3),
    tertiaryContainer: dark ? const Color(0xFF232B52) : const Color(0xFFEEF0FF),
    onTertiaryContainer: dark ? const Color(0xFFC7D2FE) : const Color(0xFF3730A3),
    surfaceContainerLow: dark ? const Color(0xFF172038) : const Color(0xFFF5F7FB),
    outline: dark ? const Color(0xFF8992AD) : const Color(0xFF7A8499),
    outlineVariant: dark ? const Color(0xFF2A3553) : const Color(0xFFE0E5EE),
    error: dark ? const Color(0xFFFDA29B) : const Color(0xFFB42318),
    errorContainer: dark ? const Color(0xFF3A1D27) : const Color(0xFFFEF3F2),
    onErrorContainer: dark ? const Color(0xFFFDA29B) : const Color(0xFFB42318),
  );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(12));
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
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
      titleTextStyle: strong(text.titleLarge?.copyWith(fontSize: 20, color: scheme.onSurface), -0.2),
    ),
    snackBarTheme: SnackBarThemeData(behavior: SnackBarBehavior.floating, shape: shape),
    scaffoldBackgroundColor: dark ? const Color(0xFF0A0D18) : const Color(0xFFF3F4F9),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: scheme.surface,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
      // Strong enough to be seen as a field (3:1).
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: scheme.outline),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: const Size(48, 52), shape: shape),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: touch,
        shape: shape,
        side: BorderSide(color: scheme.outline),
      ),
    ),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(minimumSize: touch)),
  );
}
