import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../app_controller.dart';
import '../theme/app_theme.dart';

/// Calm matte obsidian / clean light canvas with whisper-subtle ambient warmth.
class AmbientBackdrop extends StatelessWidget {
  const AmbientBackdrop({
    super.key,
    required this.palette,
    required this.child,
  });

  final AppPalette palette;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        Positioned.fill(
          child: ColoredBox(color: palette.bgBase),
        ),
        if (palette.ambientPrimary.a > 0)
          Positioned(
            top: -120,
            right: -90,
            child: IgnorePointer(
              child: Container(
                width: 280,
                height: 280,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: RadialGradient(
                    colors: [palette.ambientPrimary, Colors.transparent],
                  ),
                ),
              ),
            ),
          ),
        Positioned.fill(child: child),
      ],
    );
  }
}

/// Borderless tonal-elevation card with whisper-subtle hairline separation.
class GlassCard extends StatelessWidget {
  const GlassCard({
    super.key,
    required this.palette,
    required this.child,
    this.padding = const EdgeInsets.all(14),
    this.borderColor,
    this.backgroundColor,
    this.radius = 18,
    this.glow = false,
  });

  final AppPalette palette;
  final Widget child;
  final EdgeInsetsGeometry padding;
  final Color? borderColor;
  final Color? backgroundColor;
  final double radius;
  final bool glow;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: backgroundColor ?? palette.cardBg,
        borderRadius: BorderRadius.circular(radius),
        border: Border.all(
          color: borderColor ?? (glow ? palette.accentBorder : palette.cardBorder),
          width: glow ? 1.1 : 0.85,
        ),
        boxShadow: [
          if (glow)
            BoxShadow(
              color: palette.accentGlow.withValues(alpha: 0.14),
              blurRadius: 18,
              spreadRadius: -4,
              offset: const Offset(0, 4),
            )
          else if (!palette.isDark)
            BoxShadow(
              color: const Color(0xFF0F172A).withValues(alpha: 0.04),
              blurRadius: 10,
              offset: const Offset(0, 2),
            ),
        ],
      ),
      padding: padding,
      child: Material(
        type: MaterialType.transparency,
        child: child,
      ),
    );
  }
}

/// Crisp brand mark with zero clunky frame (directly on canvas like the approved redesigns).
class BrandLogoBadge extends StatelessWidget {
  const BrandLogoBadge({super.key, required this.palette, this.size = 34});

  final AppPalette palette;
  final double size;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: size,
      height: size,
      child: Image.asset('assets/icons/app_logo.png', fit: BoxFit.contain),
    );
  }
}

/// Compact top-left "ورود" shortcut pill displayed ONLY when no Vadana account is logged in.
class VadanaLoginButton extends StatelessWidget {
  const VadanaLoginButton({
    super.key,
    required this.controller,
    required this.palette,
    this.hideWhen = false,
  });

  final AppController controller;
  final AppPalette palette;
  final bool hideWhen;

  @override
  Widget build(BuildContext context) {
    if (hideWhen || controller.hasAnyVadanaLogin) {
      return const SizedBox.shrink();
    }
    return Tooltip(
      message: 'ورود به حساب وادانا',
      child: Material(
        key: const Key('vadana_top_login_button'),
        color: palette.accent,
        borderRadius: BorderRadius.circular(999),
        child: InkWell(
          borderRadius: BorderRadius.circular(999),
          onTap: () {
            HapticFeedback.lightImpact();
            controller.openVadanaLogin();
          },
          child: Container(
            height: 32,
            padding: const EdgeInsets.symmetric(horizontal: 11),
            alignment: Alignment.center,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.login_rounded, size: 15, color: palette.onAccent),
                const SizedBox(width: 5),
                Text(
                  'ورود',
                  style: TextStyle(
                    color: palette.onAccent,
                    fontSize: 12,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Sleek iOS/Linear-inspired 44x26 animated toggle switch (replaces chunky Material Switch).
class MinimalSwitch extends StatelessWidget {
  const MinimalSwitch({
    super.key,
    required this.palette,
    required this.value,
    required this.onChanged,
  });

  final AppPalette palette;
  final bool value;
  final ValueChanged<bool>? onChanged;

  @override
  Widget build(BuildContext context) {
    final enabled = onChanged != null;
    final trackColor = value
        ? palette.accent
        : (palette.isDark ? const Color(0xFF282D3A) : const Color(0xFFD5DAE3));
    return Semantics(
      toggled: value,
      enabled: enabled,
      child: GestureDetector(
        onTap: enabled
            ? () {
                HapticFeedback.selectionClick();
                onChanged!(!value);
              }
            : null,
        child: Opacity(
          opacity: enabled ? 1.0 : 0.45,
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 180),
            curve: Curves.easeOutCubic,
            width: 44,
            height: 26,
            padding: const EdgeInsets.all(3),
            decoration: BoxDecoration(
              color: trackColor,
              borderRadius: BorderRadius.circular(999),
            ),
            child: AnimatedAlign(
              duration: const Duration(milliseconds: 180),
              curve: Curves.easeOutCubic,
              alignment: value ? Alignment.centerRight : Alignment.centerLeft,
              child: Container(
                width: 20,
                height: 20,
                decoration: BoxDecoration(
                  color: Colors.white,
                  shape: BoxShape.circle,
                  boxShadow: [
                    BoxShadow(
                      color: Colors.black.withValues(alpha: 0.25),
                      blurRadius: 4,
                      offset: const Offset(0, 1),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Compact pill badge with optional live dot or vector icon.
class StatusPill extends StatelessWidget {
  const StatusPill({
    super.key,
    required this.label,
    required this.color,
    required this.bgColor,
    this.borderColor,
    this.dotColor,
    this.icon,
    this.showDot = false,
    this.compact = false,
  });

  final String label;
  final Color color;
  final Color bgColor;
  final Color? borderColor;
  final Color? dotColor;
  final IconData? icon;
  final bool showDot;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.symmetric(
        horizontal: compact ? 8 : 10,
        vertical: compact ? 3.5 : 5,
      ),
      decoration: BoxDecoration(
        color: bgColor,
        borderRadius: BorderRadius.circular(999),
        border: borderColor != null ? Border.all(color: borderColor!, width: 0.85) : null,
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (showDot) ...[
            Container(
              width: 6.5,
              height: 6.5,
              decoration: BoxDecoration(color: dotColor ?? color, shape: BoxShape.circle),
            ),
            const SizedBox(width: 6),
          ],
          if (icon != null) ...[
            Icon(icon, size: compact ? 13 : 14, color: color),
            const SizedBox(width: 5),
          ],
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                color: color,
                fontSize: compact ? 11 : 11.5,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Primary matte solar-gold (or restrained soft-crimson danger) CTA button.
class PrimaryGlowButton extends StatelessWidget {
  const PrimaryGlowButton({
    super.key,
    required this.palette,
    required this.label,
    required this.onPressed,
    this.icon,
    this.loading = false,
    this.danger = false,
    this.fullWidth = true,
    this.height = 46,
    this.radius = 14,
  });

  final AppPalette palette;
  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;
  final bool loading;
  final bool danger;
  final bool fullWidth;
  final double height;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final enabled = !loading && onPressed != null;
    final fg = danger ? palette.danger : palette.onAccent;
    final bg = danger ? palette.dangerBg : palette.accent;

    return Opacity(
      opacity: enabled ? 1.0 : 0.48,
      child: Container(
        height: height,
        width: fullWidth ? double.infinity : null,
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(radius),
          border: danger ? Border.all(color: palette.dangerBorder, width: 1) : null,
        ),
        child: Material(
          color: Colors.transparent,
          child: InkWell(
            borderRadius: BorderRadius.circular(radius),
            onTap: enabled
                ? () {
                    HapticFeedback.lightImpact();
                    onPressed!();
                  }
                : null,
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: fullWidth ? 18 : 14),
              child: Center(
                child: loading
                    ? SizedBox(
                        width: 19,
                        height: 19,
                        child: CircularProgressIndicator(strokeWidth: 2.2, color: fg),
                      )
                    : Row(
                        mainAxisSize: MainAxisSize.min,
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          if (icon != null) ...[
                            Icon(icon, size: 18, color: fg),
                            const SizedBox(width: 7),
                          ],
                          Flexible(
                            child: Text(
                              label,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                color: fg,
                                fontSize: 13.5,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                          ),
                        ],
                      ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Secondary tonal pill button with whisper border & haptic feedback.
class GlassPillButton extends StatelessWidget {
  const GlassPillButton({
    super.key,
    required this.palette,
    required this.label,
    required this.onPressed,
    this.icon,
    this.active = false,
    this.height = 40,
    this.radius = 999,
    this.color,
    this.bgColor,
    this.borderColor,
    this.expand = false,
  });

  final AppPalette palette;
  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;
  final bool active;
  final double height;
  final double radius;
  final Color? color;
  final Color? bgColor;
  final Color? borderColor;
  final bool expand;

  @override
  Widget build(BuildContext context) {
    final fg = color ?? (active ? palette.accentSoft : palette.textPrimary);
    final bg = bgColor ?? (active ? palette.accentBg : palette.inputBg);
    final bd = borderColor ?? (active ? palette.accentBorder : palette.cardBorder);

    final child = Material(
      color: bg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(radius),
        side: BorderSide(color: bd, width: active ? 1.1 : 0.85),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(radius),
        onTap: onPressed == null
            ? null
            : () {
                HapticFeedback.selectionClick();
                onPressed!();
              },
        child: Container(
          height: height,
          padding: const EdgeInsets.symmetric(horizontal: 13),
          alignment: Alignment.center,
          child: Row(
            mainAxisSize: expand ? MainAxisSize.max : MainAxisSize.min,
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              if (icon != null) ...[
                Icon(icon, size: 16, color: fg),
                const SizedBox(width: 6),
              ],
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: active ? FontWeight.w700 : FontWeight.w600,
                    color: fg,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
    return expand ? SizedBox(width: double.infinity, child: child) : child;
  }
}

/// Minimalist circular icon action button (frameless option for borderless headers).
class FrostedIconButton extends StatelessWidget {
  const FrostedIconButton({
    super.key,
    required this.palette,
    required this.icon,
    required this.tooltip,
    required this.onTap,
    this.active = false,
    this.danger = false,
    this.size = 40,
    this.badgeDot = false,
    this.bare = false,
    this.badgeColor,
  });

  final AppPalette palette;
  final IconData icon;
  final String tooltip;
  final VoidCallback onTap;
  final bool active;
  final bool danger;
  final double size;
  final bool badgeDot;
  final bool bare;
  final Color? badgeColor;

  @override
  Widget build(BuildContext context) {
    final bg = bare
        ? Colors.transparent
        : (danger
            ? palette.dangerBg
            : (active ? palette.accentBg : palette.cardBg));
    final bd = bare
        ? Colors.transparent
        : (danger
            ? palette.dangerBorder
            : (active ? palette.accentBorder : palette.cardBorder));
    final fg = danger
        ? palette.danger
        : (active ? palette.accent : palette.textSecondary);

    return Tooltip(
      message: tooltip,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Material(
            color: bg,
            shape: CircleBorder(
              side: bare ? BorderSide.none : BorderSide(color: bd, width: 0.85),
            ),
            child: InkWell(
              customBorder: const CircleBorder(),
              onTap: () {
                HapticFeedback.selectionClick();
                onTap();
              },
              child: SizedBox(
                width: size,
                height: size,
                child: Icon(icon, size: 20, color: fg),
              ),
            ),
          ),
          if (badgeDot)
            Positioned(
              top: bare ? 6 : 2,
              left: bare ? 6 : 2,
              child: Container(
                width: 8,
                height: 8,
                decoration: BoxDecoration(
                  color: badgeColor ?? palette.accent,
                  shape: BoxShape.circle,
                  border: Border.all(color: palette.bgBase, width: 1.5),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Calm Apple-style segmented control (dark surface pill + elevated tonal active pill).
class PillSegmentedBar extends StatelessWidget {
  const PillSegmentedBar({
    super.key,
    required this.palette,
    required this.labels,
    required this.selectedIndex,
    required this.onSelected,
    this.height = 42,
    this.radius = 14,
  });

  final AppPalette palette;
  final List<String> labels;
  final int selectedIndex;
  final ValueChanged<int> onSelected;
  final double height;
  final double radius;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: height,
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: palette.cardBg,
        borderRadius: BorderRadius.circular(radius),
        border: Border.all(color: palette.cardBorder, width: 0.85),
      ),
      child: Row(
        children: List.generate(labels.length, (i) {
          final sel = i == selectedIndex;
          return Expanded(
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: () {
                HapticFeedback.selectionClick();
                onSelected(i);
              },
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 180),
                curve: Curves.easeOutCubic,
                alignment: Alignment.center,
                padding: const EdgeInsets.symmetric(horizontal: 6),
                decoration: BoxDecoration(
                  color: sel ? palette.segmentActiveBg : Colors.transparent,
                  borderRadius: BorderRadius.circular(radius - 3),
                  boxShadow: sel && !palette.isDark
                      ? [
                          BoxShadow(
                            color: Colors.black.withValues(alpha: 0.06),
                            blurRadius: 6,
                            offset: const Offset(0, 1),
                          ),
                        ]
                      : null,
                ),
                child: Text(
                  labels[i],
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: sel ? palette.textPrimary : palette.textSecondary,
                    fontSize: 12.5,
                    fontWeight: sel ? FontWeight.w800 : FontWeight.w600,
                  ),
                ),
              ),
            ),
          );
        }),
      ),
    );
  }
}

/// Sleek Account Switcher Bottom Sheet (replaces the cluttered floating account bar on Live Chat).
Future<void> showAccountSwitcherSheet(
  BuildContext context, {
  required AppController controller,
  required AppPalette palette,
}) async {
  HapticFeedback.lightImpact();
  await showModalBottomSheet<void>(
    context: context,
    backgroundColor: palette.bgElevated,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
    ),
    builder: (ctx) => ListenableBuilder(
      listenable: controller,
      builder: (ctx, _) {
        final runtimes = controller.allRuntimes;
        final activeId = controller.activeRuntime.config.id;
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Center(
                  child: Container(
                    width: 38,
                    height: 4,
                    decoration: BoxDecoration(
                      color: palette.textMuted.withValues(alpha: 0.35),
                      borderRadius: BorderRadius.circular(999),
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'انتخاب اکانت فعال',
                        style: TextStyle(
                          color: palette.textPrimary,
                          fontSize: 15.5,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                    TextButton.icon(
                      onPressed: () {
                        Navigator.pop(ctx);
                        showAddAccountDialog(context, controller, palette);
                      },
                      icon: Icon(Icons.add_rounded, size: 17, color: palette.accent),
                      label: Text(
                        'افزودن اکانت',
                        style: TextStyle(
                          color: palette.accent,
                          fontSize: 12.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Flexible(
                  child: ListView.separated(
                    shrinkWrap: true,
                    itemCount: runtimes.length,
                    separatorBuilder: (_, _) => const SizedBox(height: 8),
                    itemBuilder: (c, i) {
                      final rt = runtimes[i];
                      final sel = rt.config.id == activeId;
                      final dotColor = rt.isConnected
                          ? palette.success
                          : (rt.isBusyConnecting ? palette.warn : palette.textMuted);
                      final sub = rt.isConnected
                          ? (rt.roomTitle.isNotEmpty ? 'متصل • ${rt.roomTitle}' : 'متصل به کلاس')
                          : (rt.config.studentName.isNotEmpty
                              ? rt.config.studentName
                              : rt.connStatusText);
                      return Material(
                        color: sel ? palette.accentBg : palette.cardBg,
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(14),
                          side: BorderSide(
                            color: sel ? palette.accentBorder : palette.cardBorder,
                          ),
                        ),
                        child: InkWell(
                          borderRadius: BorderRadius.circular(14),
                          onTap: () {
                            HapticFeedback.selectionClick();
                            controller.switchAccount(rt.config.id);
                            Navigator.pop(ctx);
                          },
                          child: Padding(
                            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                            child: Row(
                              children: [
                                Container(
                                  width: 8,
                                  height: 8,
                                  decoration: BoxDecoration(color: dotColor, shape: BoxShape.circle),
                                ),
                                const SizedBox(width: 11),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        rt.config.label,
                                        style: TextStyle(
                                          color: sel ? palette.accentSoft : palette.textPrimary,
                                          fontSize: 13.5,
                                          fontWeight: FontWeight.w800,
                                        ),
                                      ),
                                      const SizedBox(height: 2),
                                      Text(
                                        sub,
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: TextStyle(color: palette.textMuted, fontSize: 11.5),
                                      ),
                                    ],
                                  ),
                                ),
                                if (rt.unreadCount > 0) ...[
                                  Container(
                                    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                                    decoration: BoxDecoration(
                                      color: palette.danger,
                                      borderRadius: BorderRadius.circular(999),
                                    ),
                                    child: Text(
                                      toPersianDigits(rt.unreadCount > 99 ? '99+' : rt.unreadCount),
                                      style: const TextStyle(
                                        color: Colors.white,
                                        fontSize: 10.5,
                                        fontWeight: FontWeight.w800,
                                      ),
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                ],
                                if (sel)
                                  Icon(Icons.check_circle_rounded, color: palette.accent, size: 20),
                                const SizedBox(width: 6),
                                FrostedIconButton(
                                  key: Key('account_switcher_delete_${rt.config.id}'),
                                  palette: palette,
                                  icon: Icons.delete_outline_rounded,
                                  tooltip: runtimes.length <= 1 ? 'حذف و پاک‌سازی اکانت' : 'حذف اکانت',
                                  size: 32,
                                  danger: true,
                                  onTap: () async {
                                    await confirmAndDeleteAccount(
                                      context: ctx,
                                      controller: controller,
                                      palette: palette,
                                      runtime: rt,
                                    );
                                  },
                                ),
                              ],
                            ),
                          ),
                        ),
                      );
                    },
                  ),
                ),
              ],
            ),
          ),
        );
      },
    ),
  );
}

/// Confirmation dialog for deleting an account (or wiping & resetting the sole account).
Future<bool> confirmAndDeleteAccount({
  required BuildContext context,
  required AppController controller,
  required AppPalette palette,
  required AccountRuntime runtime,
}) async {
  HapticFeedback.lightImpact();
  final isLast = controller.allRuntimes.length <= 1;
  final label = runtime.config.label;
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (dctx) => AlertDialog(
      backgroundColor: palette.bgElevated,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(color: palette.cardBorder),
      ),
      title: Row(
        children: [
          Icon(Icons.delete_outline_rounded, color: palette.danger, size: 22),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              isLast ? 'حذف و پاک‌سازی اکانت' : 'حذف اکانت',
              style: TextStyle(
                color: palette.textPrimary,
                fontSize: 15.5,
                fontWeight: FontWeight.w800,
              ),
            ),
          ),
        ],
      ),
      content: Text(
        isLast
            ? 'آیا از حذف اکانت «$label» مطمئن هستید؟\n\nتمام اطلاعات ورود وادانا، رمز ذخیره‌شده، دروس و تاریخچه چت این اکانت پاک شده و یک اکانت خالی و تازه جایگزین می‌شود.'
            : 'آیا از حذف کامل اکانت «$label» و تمام اطلاعات ورود، رمز ذخیره‌شده و تاریخچه چت آن مطمئن هستید؟',
        style: TextStyle(color: palette.textSecondary, fontSize: 13, height: 1.6),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(dctx).pop(false),
          child: Text('انصراف', style: TextStyle(color: palette.textMuted)),
        ),
        FilledButton(
          style: FilledButton.styleFrom(
            backgroundColor: palette.danger,
            foregroundColor: Colors.white,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(11)),
          ),
          onPressed: () => Navigator.of(dctx).pop(true),
          child: Text(isLast ? 'حذف و پاک‌سازی' : 'حذف اکانت'),
        ),
      ],
    ),
  );
  if (confirmed != true) return false;
  final ok = await controller.removeAccount(runtime.config.id);
  if (ok && context.mounted) {
    showActionToast(
      context,
      palette,
      isLast ? 'اکانت «$label» حذف و بازنشانی شد' : 'اکانت «$label» با موفقیت حذف شد',
      isSuccess: true,
    );
  }
  return ok;
}

/// Reusable sleek Bottom Sheet selector (replaces clunky Material Dropdowns!).
Future<T?> showFrostedPickerSheet<T>({
  required BuildContext context,
  required AppPalette palette,
  required String title,
  required List<({T value, String label, String? subtitle})> options,
  required T selectedValue,
}) {
  return showModalBottomSheet<T>(
    context: context,
    backgroundColor: palette.bgElevated,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
    ),
    builder: (ctx) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Center(
              child: Container(
                width: 38,
                height: 4,
                decoration: BoxDecoration(
                  color: palette.textMuted.withValues(alpha: 0.35),
                  borderRadius: BorderRadius.circular(999),
                ),
              ),
            ),
            const SizedBox(height: 14),
            Text(
              title,
              style: TextStyle(color: palette.textPrimary, fontSize: 15.5, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 10),
            Flexible(
              child: ListView.separated(
                shrinkWrap: true,
                itemCount: options.length,
                separatorBuilder: (_, _) => const SizedBox(height: 6),
                itemBuilder: (c, i) {
                  final opt = options[i];
                  final sel = opt.value == selectedValue;
                  return Material(
                    color: sel ? palette.accentBg : palette.cardBg,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(14),
                      side: BorderSide(color: sel ? palette.accentBorder : palette.cardBorder),
                    ),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(14),
                      onTap: () {
                        HapticFeedback.selectionClick();
                        Navigator.pop(ctx, opt.value);
                      },
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                        child: Row(
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    opt.label,
                                    style: TextStyle(
                                      color: sel ? palette.accentSoft : palette.textPrimary,
                                      fontSize: 13.5,
                                      fontWeight: sel ? FontWeight.w800 : FontWeight.w600,
                                    ),
                                  ),
                                  if (opt.subtitle != null && opt.subtitle!.isNotEmpty)
                                    Text(
                                      opt.subtitle!,
                                      style: TextStyle(color: palette.textMuted, fontSize: 11.5),
                                    ),
                                ],
                              ),
                            ),
                            if (sel) Icon(Icons.check_circle_rounded, color: palette.accent, size: 20),
                          ],
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

Future<void> showAddAccountDialog(
  BuildContext context,
  AppController controller,
  AppPalette palette,
) async {
  final textCtrl = TextEditingController(
    text: 'اکانت ${toPersianDigits(controller.settings.accounts.length + 1)}',
  );
  await showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      backgroundColor: palette.bgElevated,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
      title: Text(
        'افزودن اکانت جدید',
        style: TextStyle(color: palette.textPrimary, fontWeight: FontWeight.w800, fontSize: 16),
      ),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'هر اکانت نشست ادوبی کانکت، پیام‌ها، تایمر، کلاس‌های وادانا و آزمون‌های کاملاً مجزا دارد و همزمان بدون تداخل اجرا می‌شود.',
            style: TextStyle(color: palette.textSecondary, fontSize: 12.5, height: 1.5),
          ),
          const SizedBox(height: 14),
          TextField(
            controller: textCtrl,
            autofocus: true,
            decoration: const InputDecoration(
              labelText: 'نام نمایشی اکانت (مثلاً اکانت ۲ یا نام دانشجو)',
            ),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx),
          child: Text('انصراف', style: TextStyle(color: palette.textMuted)),
        ),
        ElevatedButton(
          style: ElevatedButton.styleFrom(
            backgroundColor: palette.accent,
            foregroundColor: palette.onAccent,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
          ),
          onPressed: () {
            controller.addAccount(textCtrl.text);
            Navigator.pop(ctx);
          },
          child: const Text('افزودن', style: TextStyle(fontWeight: FontWeight.w800)),
        ),
      ],
    ),
  );
}

/// Sleek floating toast confirmation for user toggles and saved settings.
void showActionToast(
  BuildContext context,
  AppPalette palette,
  String message, {
  bool isSuccess = true,
}) {
  final messenger = ScaffoldMessenger.maybeOf(context);
  if (messenger == null || message.trim().isEmpty) return;
  messenger.clearSnackBars();
  final bg = isSuccess
      ? (palette.isDark ? const Color(0xFF0F261E) : const Color(0xFFECFDF5))
      : (palette.isDark ? const Color(0xFF1A1D26) : const Color(0xFFF8FAFC));
  final border = isSuccess
      ? palette.success.withValues(alpha: 0.55)
      : palette.cardBorder;
  final fg = isSuccess
      ? (palette.isDark ? const Color(0xFFECFDF5) : const Color(0xFF065F46))
      : palette.textPrimary;
  messenger.showSnackBar(
    SnackBar(
      behavior: SnackBarBehavior.floating,
      elevation: 0,
      backgroundColor: Colors.transparent,
      padding: EdgeInsets.zero,
      margin: const EdgeInsets.fromLTRB(16, 0, 16, 12),
      duration: const Duration(milliseconds: 1900),
      content: Container(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: border, width: 1.0),
          boxShadow: [
            BoxShadow(
              color: Colors.black.withValues(alpha: palette.isDark ? 0.36 : 0.10),
              blurRadius: 16,
              offset: const Offset(0, 6),
            ),
          ],
        ),
        child: Row(
          children: [
            Icon(
              isSuccess ? Icons.check_circle_rounded : Icons.info_outline_rounded,
              color: isSuccess ? palette.success : palette.textSecondary,
              size: 19,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                message,
                style: TextStyle(
                  color: fg,
                  fontSize: 12.5,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

const String developerSiteUrl = 'https://maziyar.tech';
const String developerSiteDisplay = 'maziyar.tech';

/// Clean, clickable developer website footer pill (`maziyar.tech`).
class DeveloperSiteFooter extends StatelessWidget {
  const DeveloperSiteFooter({
    super.key,
    required this.palette,
    required this.onTap,
    this.compact = false,
  });

  final AppPalette palette;
  final VoidCallback onTap;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: InkWell(
        borderRadius: BorderRadius.circular(999),
        onTap: () {
          HapticFeedback.selectionClick();
          onTap();
        },
        child: Padding(
          padding: EdgeInsets.symmetric(
            horizontal: compact ? 8 : 12,
            vertical: compact ? 4 : 6,
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            textDirection: TextDirection.ltr,
            children: [
              Icon(
                Icons.language_rounded,
                size: compact ? 13 : 14,
                color: palette.textMuted,
              ),
              const SizedBox(width: 5),
              Text(
                developerSiteDisplay,
                style: TextStyle(
                  color: palette.textSecondary,
                  fontSize: compact ? 11 : 12,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 0.2,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
