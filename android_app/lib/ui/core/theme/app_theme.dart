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
    required this.segmentActiveBg,
    required this.bubbleIncoming,
    required this.bubbleOutgoing,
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
  final Color segmentActiveBg;
  final Color bubbleIncoming;
  final Color bubbleOutgoing;

  static AppPalette resolve({required bool isDark, required String accentTheme}) {
    final isYellow = accentTheme != 'green';
    if (isDark) {
      final accent = isYellow ? const Color(0xFFF5C542) : const Color(0xFF34D399);
      final accentDeep = isYellow ? const Color(0xFFE5A91A) : const Color(0xFF10B981);
      final accentSoft = isYellow ? const Color(0xFFFBE08A) : const Color(0xFF6EE7B7);
      return AppPalette(
        isDark: true,
        bgBase: const Color(0xFF0A0B0E),
        bgElevated: const Color(0xFF111319),
        cardBg: const Color(0xFF13151B),
        cardSubtle: const Color(0xFF171A22),
        cardBorder: const Color(0x0DFFFFFF),
        hairline: const Color(0x0FFFFFFF),
        inputBg: const Color(0xFF1B1E27),
        inputBorder: const Color(0x12FFFFFF),
        pillBg: const Color(0xFF1C2029),
        textPrimary: const Color(0xFFF4F5F7),
        textSecondary: const Color(0xFF9AA0AD),
        textMuted: const Color(0xFF5E6574),
        accent: accent,
        accentDeep: accentDeep,
        accentSoft: accentSoft,
        accentBg: accent.withValues(alpha: 0.13),
        accentBorder: accent.withValues(alpha: 0.42),
        accentGlow: accent.withValues(alpha: 0.22),
        onAccent: const Color(0xFF0D0E12),
        success: const Color(0xFF34D399),
        successBg: const Color(0x1C34D399),
        successBorder: const Color(0x4434D399),
        warn: const Color(0xFFF59E0B),
        warnBg: const Color(0x1CF59E0B),
        warnBorder: const Color(0x44F59E0B),
        danger: const Color(0xFFF87171),
        dangerBg: const Color(0x21EF4444),
        dangerBorder: const Color(0x4DEF4444),
        navBg: const Color(0xFF0D0F14),
        ambientPrimary: accent.withValues(alpha: 0.035),
        ambientSecondary: Colors.transparent,
        segmentActiveBg: const Color(0xFF232733),
        bubbleIncoming: const Color(0xFF161921),
        bubbleOutgoing: isYellow ? const Color(0xFF211E13) : const Color(0xFF11211B),
      );
    }

    final accent = isYellow ? const Color(0xFFD99B06) : const Color(0xFF16A34A);
    final accentDeep = isYellow ? const Color(0xFFB47D04) : const Color(0xFF15803D);
    final accentSoft = isYellow ? const Color(0xFF926105) : const Color(0xFF15803D);
    return AppPalette(
      isDark: false,
      bgBase: const Color(0xFFF5F6F8),
      bgElevated: const Color(0xFFFFFFFF),
      cardBg: const Color(0xFFFFFFFF),
      cardSubtle: const Color(0xFFF1F3F6),
      cardBorder: const Color(0x120F172A),
      hairline: const Color(0x100F172A),
      inputBg: const Color(0xFFEEF1F5),
      inputBorder: const Color(0x160F172A),
      pillBg: const Color(0xFFEAEEF4),
      textPrimary: const Color(0xFF111318),
      textSecondary: const Color(0xFF4B5563),
      textMuted: const Color(0xFF838C9B),
      accent: accent,
      accentDeep: accentDeep,
      accentSoft: accentSoft,
      accentBg: accent.withValues(alpha: 0.12),
      accentBorder: accent.withValues(alpha: 0.38),
      accentGlow: accent.withValues(alpha: 0.18),
      onAccent: Colors.white,
      success: const Color(0xFF16A34A),
      successBg: const Color(0x1816A34A),
      successBorder: const Color(0x4016A34A),
      warn: const Color(0xFFD97706),
      warnBg: const Color(0x18D97706),
      warnBorder: const Color(0x40D97706),
      danger: const Color(0xFFDC2626),
      dangerBg: const Color(0x16DC2626),
      dangerBorder: const Color(0x3CDC2626),
      navBg: const Color(0xFFFFFFFF),
      ambientPrimary: Colors.transparent,
      ambientSecondary: Colors.transparent,
      segmentActiveBg: const Color(0xFFFFFFFF),
      bubbleIncoming: const Color(0xFFFFFFFF),
      bubbleOutgoing: isYellow ? const Color(0xFFFEF7E0) : const Color(0xFFE8F9EE),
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
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: BorderSide(color: p.inputBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: BorderSide(color: p.inputBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: BorderSide(color: p.accent.withValues(alpha: 0.7), width: 1.2),
        ),
      ),
      sliderTheme: SliderThemeData(
        activeTrackColor: p.accent,
        inactiveTrackColor: p.pillBg,
        thumbColor: p.accent,
        overlayColor: p.accentGlow,
        trackHeight: 3.5,
        tickMarkShape: SliderTickMarkShape.noTickMark,
        thumbShape: const RoundSliderThumbShape(enabledThumbRadius: 7.5),
      ),
      switchTheme: SwitchThemeData(
        thumbColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected) ? Colors.white : p.textSecondary,
        ),
        trackColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected) ? p.accent : p.pillBg,
        ),
        trackOutlineColor: WidgetStateProperty.all(Colors.transparent),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: p.isDark ? const Color(0xFF1D212B) : const Color(0xFF111318),
        contentTextStyle: const TextStyle(fontFamily: 'Vazirmatn', color: Colors.white, fontSize: 13),
        behavior: SnackBarBehavior.floating,
        insetPadding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
    );
  }
}
