import 'package:flutter/material.dart';

class AppPalette {
  const AppPalette({
    required this.isDark,
    required this.bgBase,
    required this.bgElevated,
    required this.cardBg,
    required this.cardSubtle,
    required this.cardBorder,
    required this.hairline,
    required this.inputBg,
    required this.inputBorder,
    required this.pillBg,
    required this.textPrimary,
    required this.textSecondary,
    required this.textMuted,
    required this.accent,
    required this.accentDeep,
    required this.accentSoft,
    required this.accentBg,
    required this.accentBorder,
    required this.accentGlow,
    required this.onAccent,
    required this.success,
    required this.successBg,
    required this.successBorder,
    required this.warn,
    required this.warnBg,
    required this.warnBorder,
    required this.danger,
    required this.dangerBg,
    required this.dangerBorder,
    required this.navBg,
    required this.ambientPrimary,
    required this.ambientSecondary,
  });

  final bool isDark;
  final Color bgBase;
  final Color bgElevated;
  final Color cardBg;
  final Color cardSubtle;
  final Color cardBorder;
  final Color hairline;
  final Color inputBg;
  final Color inputBorder;
  final Color pillBg;
  final Color textPrimary;
  final Color textSecondary;
  final Color textMuted;
  final Color accent;
  final Color accentDeep;
  final Color accentSoft;
  final Color accentBg;
  final Color accentBorder;
  final Color accentGlow;
  final Color onAccent;
  final Color success;
  final Color successBg;
  final Color successBorder;
  final Color warn;
  final Color warnBg;
  final Color warnBorder;
  final Color danger;
  final Color dangerBg;
  final Color dangerBorder;
  final Color navBg;
  final Color ambientPrimary;
  final Color ambientSecondary;

  static AppPalette resolve({required bool isDark, required String accentTheme}) {
    final isYellow = accentTheme != 'green';
    if (isDark) {
      final accent = isYellow ? const Color(0xFFFACC15) : const Color(0xFF22C55E);
      final accentDeep = isYellow ? const Color(0xFFEAB308) : const Color(0xFF16A34A);
      final accentSoft = isYellow ? const Color(0xFFFDE047) : const Color(0xFF4ADE80);
      return AppPalette(
        isDark: true,
        bgBase: const Color(0xFF090C12),
        bgElevated: const Color(0xFF111622),
        cardBg: const Color(0xD9151B27),
        cardSubtle: const Color(0xB3121722),
        cardBorder: const Color(0x1AFFFFFF),
        hairline: const Color(0x14FFFFFF),
        inputBg: const Color(0xFF0D111A),
        inputBorder: const Color(0x21FFFFFF),
        pillBg: const Color(0x17FFFFFF),
        textPrimary: const Color(0xFFF8FAFC),
        textSecondary: const Color(0xFFCBD5E1),
        textMuted: const Color(0xFF8B99B0),
        accent: accent,
        accentDeep: accentDeep,
        accentSoft: accentSoft,
        accentBg: accent.withValues(alpha: 0.14),
        accentBorder: accent.withValues(alpha: 0.55),
        accentGlow: accent.withValues(alpha: 0.24),
        onAccent: const Color(0xFF0B0E14),
        success: const Color(0xFF22C55E),
        successBg: const Color(0x2122C55E),
        successBorder: const Color(0x6622C55E),
        warn: const Color(0xFFF59E0B),
        warnBg: const Color(0x21F59E0B),
        warnBorder: const Color(0x66F59E0B),
        danger: const Color(0xFFEF4444),
        dangerBg: const Color(0x24EF4444),
        dangerBorder: const Color(0x66EF4444),
        navBg: const Color(0xF00E121B),
        ambientPrimary: accent.withValues(alpha: 0.10),
        ambientSecondary: isYellow
            ? const Color(0xFF38BDF8).withValues(alpha: 0.05)
            : const Color(0xFF14B8A6).withValues(alpha: 0.06),
      );
    }

    final accent = isYellow ? const Color(0xFFEAB308) : const Color(0xFF16A34A);
    final accentDeep = isYellow ? const Color(0xFFCA8A04) : const Color(0xFF15803D);
    final accentSoft = isYellow ? const Color(0xFFA16207) : const Color(0xFF15803D);
    return AppPalette(
      isDark: false,
      bgBase: const Color(0xFFF3F5FA),
      bgElevated: const Color(0xFFFFFFFF),
      cardBg: const Color(0xF2FFFFFF),
      cardSubtle: const Color(0xE0F8FAFC),
      cardBorder: const Color(0x1C0F172A),
      hairline: const Color(0x120F172A),
      inputBg: const Color(0xFFEEF2F8),
      inputBorder: const Color(0x240F172A),
      pillBg: const Color(0x120F172A),
      textPrimary: const Color(0xFF0F172A),
      textSecondary: const Color(0xFF334155),
      textMuted: const Color(0xFF64748B),
      accent: accent,
      accentDeep: accentDeep,
      accentSoft: accentSoft,
      accentBg: accent.withValues(alpha: 0.16),
      accentBorder: accent.withValues(alpha: 0.52),
      accentGlow: accent.withValues(alpha: 0.22),
      onAccent: isYellow ? const Color(0xFF0F172A) : Colors.white,
      success: const Color(0xFF16A34A),
      successBg: const Color(0x1A16A34A),
      successBorder: const Color(0x5516A34A),
      warn: const Color(0xFFD97706),
      warnBg: const Color(0x1AD97706),
      warnBorder: const Color(0x55D97706),
      danger: const Color(0xFFDC2626),
      dangerBg: const Color(0x1ADC2626),
      dangerBorder: const Color(0x55DC2626),
      navBg: const Color(0xF5FFFFFF),
      ambientPrimary: accent.withValues(alpha: 0.10),
      ambientSecondary: const Color(0xFF6366F1).withValues(alpha: 0.04),
    );
  }
}

class AppThemeBuilder {
  static ThemeData build(AppPalette p) {
    final brightness = p.isDark ? Brightness.dark : Brightness.light;
    final scheme = ColorScheme.fromSeed(
      seedColor: p.accent,
      brightness: brightness,
      primary: p.accent,
      onPrimary: p.onAccent,
      surface: p.bgBase,
      onSurface: p.textPrimary,
      error: p.danger,
    );

    return ThemeData(
      useMaterial3: true,
      brightness: brightness,
      colorScheme: scheme,
      fontFamily: 'Vazirmatn',
      scaffoldBackgroundColor: p.bgBase,
      cardColor: p.cardBg,
      dividerColor: p.hairline,
      splashFactory: InkRipple.splashFactory,
      textTheme: ThemeData(brightness: brightness).textTheme.apply(
            fontFamily: 'Vazirmatn',
            bodyColor: p.textPrimary,
            displayColor: p.textPrimary,
          ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: p.inputBg,
        hintStyle: TextStyle(color: p.textMuted, fontSize: 13),
        labelStyle: TextStyle(color: p.textSecondary, fontSize: 12.5),
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: p.inputBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: p.inputBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: p.accent, width: 1.5),
        ),
      ),
      switchTheme: SwitchThemeData(
        thumbColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected) ? Colors.white : p.textMuted,
        ),
        trackColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected) ? p.accent : p.pillBg,
        ),
        trackOutlineColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected) ? Colors.transparent : p.cardBorder,
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: p.isDark ? const Color(0xFF1C2333) : const Color(0xFF0F172A),
        contentTextStyle: const TextStyle(fontFamily: 'Vazirmatn', color: Colors.white, fontSize: 13),
        behavior: SnackBarBehavior.floating,
        insetPadding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
    );
  }
}
