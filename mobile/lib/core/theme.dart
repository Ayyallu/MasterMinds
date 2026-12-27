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
    surfaceContainerLow: dark ? const Color(0xFF172038) : const Color(0xFFF5F7FB),
    outline: dark ? const Color(0xFF8992AD) : const Color(0xFF7A8499),
    outlineVariant: dark ? const Color(0xFF2A3553) : const Color(0xFFE0E5EE),
    error: dark ? const Color(0xFFFDA29B) : const Color(0xFFB42318),
    errorContainer: dark ? const Color(0xFF3A1D27) : const Color(0xFFFEF3F2),
    onErrorContainer: dark ? const Color(0xFFFDA29B) : const Color(0xFFB42318),
  );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(12));
  const touch = Size(48, 48);
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: dark ? const Color(0xFF0A0D18) : const Color(0xFFF3F4F9),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: scheme.surface,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: const Size(48, 52), shape: shape),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(minimumSize: touch, shape: shape),
    ),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(minimumSize: touch)),
  );
}
