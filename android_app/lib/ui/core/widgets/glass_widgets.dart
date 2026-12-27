import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../app_controller.dart';
import '../theme/app_theme.dart';

/// Ambient dark-obsidian / soft-light canvas with subtle warm golden radial glow,
/// matching the exact atmosphere of our 8 approved Nano Banana screens.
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
        Positioned(
          top: -90,
          right: -70,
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
        Positioned(
          bottom: 40,
          left: -90,
          child: IgnorePointer(
            child: Container(
              width: 260,
              height: 260,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: RadialGradient(
                  colors: [palette.ambientSecondary, Colors.transparent],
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

/// Clean single-layer translucent card with optional subtle ambient highlight.
class GlassCard extends StatelessWidget {
  const GlassCard({
    super.key,
    required this.palette,
    required this.child,
    this.padding = const EdgeInsets.all(14),
    this.borderColor,
    this.backgroundColor,
    this.radius = 20,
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
          width: glow ? 1.2 : 1,
        ),
        boxShadow: [
          if (glow)
            BoxShadow(
              color: palette.accentGlow,
              blurRadius: 22,
              spreadRadius: -4,
              offset: const Offset(0, 6),
            )
          else if (palette.isDark)
            BoxShadow(
              color: Colors.black.withValues(alpha: 0.28),
              blurRadius: 16,
              offset: const Offset(0, 6),
            )
          else
            BoxShadow(
              color: const Color(0xFF0F172A).withValues(alpha: 0.05),
              blurRadius: 14,
              offset: const Offset(0, 4),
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

/// Crisp brand mark with dark rounded frame (matches all 8 mockups).
class BrandLogoBadge extends StatelessWidget {
  const BrandLogoBadge({super.key, required this.palette, this.size = 38});

  final AppPalette palette;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      padding: EdgeInsets.all(size * 0.12),
      decoration: BoxDecoration(
        color: palette.isDark ? const Color(0xFF141A26) : const Color(0xFF0F172A),
        borderRadius: BorderRadius.circular(size * 0.28),
        border: Border.all(color: palette.accentBorder.withValues(alpha: 0.45)),
      ),
      child: Image.asset('assets/icons/app_logo.png', fit: BoxFit.contain),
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
    this.icon,
    this.showDot = false,
    this.compact = false,
  });

  final String label;
  final Color color;
  final Color bgColor;
  final Color? borderColor;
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
        border: Border.all(color: borderColor ?? color.withValues(alpha: 0.4)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (showDot) ...[
            Container(
              width: 7,
              height: 7,
              decoration: BoxDecoration(color: color, shape: BoxShape.circle),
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

/// Primary golden-gradient (or danger) CTA button with soft glow and haptic press.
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
    this.height = 48,
    this.radius = 15,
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
    final fg = danger ? Colors.white : palette.onAccent;
    final gradColors = danger
        ? [palette.danger, const Color(0xFFDC2626)]
        : [palette.accent, palette.accentDeep];

    return Opacity(
      opacity: enabled ? 1.0 : 0.55,
      child: Container(
        height: height,
        width: fullWidth ? double.infinity : null,
        decoration: BoxDecoration(
          gradient: LinearGradient(colors: gradColors),
          borderRadius: BorderRadius.circular(radius),
          boxShadow: enabled
              ? [
                  BoxShadow(
                    color: (danger ? palette.danger : palette.accent).withValues(alpha: 0.28),
                    blurRadius: 16,
                    offset: const Offset(0, 4),
                  ),
                ]
              : null,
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
              padding: EdgeInsets.symmetric(horizontal: fullWidth ? 18 : 13),
              child: Center(
                child: loading
                    ? SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2.2, color: fg),
                      )
                    : Row(
                        mainAxisSize: MainAxisSize.min,
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          if (icon != null) ...[
                            Icon(icon, size: 19, color: fg),
                            const SizedBox(width: 8),
                          ],
                          Flexible(
                            child: Text(
                              label,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                color: fg,
                                fontSize: 14,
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

/// Secondary frosted pill / outlined button with haptic feedback.
class GlassPillButton extends StatelessWidget {
  const GlassPillButton({
    super.key,
    required this.palette,
    required this.label,
    required this.onPressed,
    this.icon,
    this.active = false,
    this.height = 42,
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
    final bg = bgColor ?? (active ? palette.accentBg : palette.cardSubtle);
    final bd = borderColor ?? (active ? palette.accentBorder : palette.cardBorder);

    final child = Material(
      color: bg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(radius),
        side: BorderSide(color: bd, width: active ? 1.3 : 1),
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
                Icon(icon, size: 17, color: fg),
                const SizedBox(width: 6),
              ],
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: active ? FontWeight.w800 : FontWeight.w700,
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

/// Circular 44dp frosted icon action button (e.g. controls, search, back, refresh).
class FrostedIconButton extends StatelessWidget {
  const FrostedIconButton({
    super.key,
    required this.palette,
    required this.icon,
    required this.tooltip,
    required this.onTap,
    this.active = false,
    this.danger = false,
    this.size = 44,
    this.badgeDot = false,
  });

  final AppPalette palette;
  final IconData icon;
  final String tooltip;
  final VoidCallback onTap;
  final bool active;
  final bool danger;
  final double size;
  final bool badgeDot;

  @override
  Widget build(BuildContext context) {
    final bg = danger
        ? palette.dangerBg
        : (active ? palette.accentBg : palette.cardSubtle);
    final bd = danger
        ? palette.dangerBorder
        : (active ? palette.accentBorder : palette.cardBorder);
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
            shape: CircleBorder(side: BorderSide(color: bd)),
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
              top: 2,
              left: 2,
              child: Container(
                width: 9,
                height: 9,
                decoration: BoxDecoration(
                  color: palette.danger,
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

/// Sleek full-width pill segmented control (used in Quizzes, Settings Theme, etc.).
class PillSegmentedBar extends StatelessWidget {
  const PillSegmentedBar({
    super.key,
    required this.palette,
    required this.labels,
    required this.selectedIndex,
    required this.onSelected,
  });

  final AppPalette palette;
  final List<String> labels;
  final int selectedIndex;
  final ValueChanged<int> onSelected;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 44,
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: palette.cardSubtle,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: palette.cardBorder),
      ),
      child: Row(
        children: List.generate(labels.length, (i) {
          final sel = i == selectedIndex;
          return Expanded(
            child: GestureDetector(
              onTap: () {
                HapticFeedback.selectionClick();
                onSelected(i);
              },
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 190),
                curve: Curves.easeOutCubic,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: sel ? palette.accent : Colors.transparent,
                  borderRadius: BorderRadius.circular(999),
                  boxShadow: sel
                      ? [
                          BoxShadow(
                            color: palette.accentGlow,
                            blurRadius: 10,
                            offset: const Offset(0, 2),
                          ),
                        ]
                      : null,
                ),
                child: Text(
                  labels[i],
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: sel ? palette.onAccent : palette.textSecondary,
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

/// Sleek multi-account pill switcher with glowing active border & floating red unread badge
/// (exact match to Nano Banana Screen 1).
class AccountSwitcherBar extends StatelessWidget {
  const AccountSwitcherBar({
    super.key,
    required this.controller,
    required this.palette,
    this.onAddAccount,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback? onAddAccount;

  @override
  Widget build(BuildContext context) {
    final runtimes = controller.allRuntimes;
    final activeId = controller.activeRuntime.config.id;

    return SizedBox(
      height: 48,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        clipBehavior: Clip.none,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        itemCount: runtimes.length + 1,
        separatorBuilder: (_, _) => const SizedBox(width: 10),
        itemBuilder: (context, index) {
          if (index == runtimes.length) {
            return FrostedIconButton(
              palette: palette,
              icon: Icons.add_rounded,
              tooltip: 'افزودن اکانت جدید',
              size: 42,
              onTap: onAddAccount ?? () => showAddAccountDialog(context, controller, palette),
            );
          }

          final rt = runtimes[index];
          final selected = rt.config.id == activeId;
          final dotColor = rt.isConnected
              ? palette.success
              : (rt.isBusyConnecting ? palette.warn : palette.textMuted);
          final labelText = rt.config.studentName.isNotEmpty
              ? '${rt.config.label} (${rt.config.studentName.split(' ').first})'
              : rt.config.label;

          return Stack(
            clipBehavior: Clip.none,
            children: [
              Material(
                color: selected ? palette.accentBg : palette.cardSubtle,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(999),
                  side: BorderSide(
                    color: selected ? palette.accent : palette.cardBorder,
                    width: selected ? 1.5 : 1,
                  ),
                ),
                child: InkWell(
                  borderRadius: BorderRadius.circular(999),
                  onTap: () {
                    HapticFeedback.selectionClick();
                    controller.switchAccount(rt.config.id);
                  },
                  child: Container(
                    height: 42,
                    padding: const EdgeInsets.symmetric(horizontal: 15),
                    alignment: Alignment.center,
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Container(
                          width: 8,
                          height: 8,
                          decoration: BoxDecoration(
                            color: dotColor,
                            shape: BoxShape.circle,
                            boxShadow: rt.isConnected
                                ? [BoxShadow(color: palette.success.withValues(alpha: 0.6), blurRadius: 6)]
                                : null,
                          ),
                        ),
                        const SizedBox(width: 8),
                        Text(
                          labelText,
                          style: TextStyle(
                            color: selected ? palette.textPrimary : palette.textSecondary,
                            fontSize: 13,
                            fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
              if (rt.unreadCount > 0)
                Positioned(
                  top: -5,
                  left: -4,
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                    decoration: BoxDecoration(
                      color: palette.danger,
                      borderRadius: BorderRadius.circular(999),
                      border: Border.all(color: palette.bgBase, width: 1.5),
                    ),
                    child: Text(
                      toPersianDigits(rt.unreadCount > 99 ? '99+' : rt.unreadCount),
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 10,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                ),
            ],
          );
        },
      ),
    );
  }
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
                width: 40,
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
                    color: sel ? palette.accentBg : palette.cardSubtle,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(14),
                      side: BorderSide(color: sel ? palette.accent : palette.cardBorder),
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
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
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
