import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'core/app_controller.dart';
import 'core/theme/app_theme.dart';
import 'core/widgets/glass_widgets.dart';
import 'features/automation/automation_screen.dart';
import 'features/connection/connection_screen.dart';
import 'features/gemini_live/gemini_live_screen.dart';
import 'features/live_chat/live_chat_screen.dart';
import 'features/quizzes/quizzes_screen.dart';
import 'features/reports/reports_screen.dart';
import 'features/settings/settings_screen.dart';

class AppShell extends StatefulWidget {
  const AppShell({super.key, required this.controller});

  final AppController controller;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      widget.controller.refreshPermissionsAndVpn();
    }
  }

  void _openGeminiMiniSheet(AppPalette palette) {
    HapticFeedback.lightImpact();
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: palette.bgElevated,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(26)),
      ),
      builder: (ctx) => ListenableBuilder(
        listenable: widget.controller,
        builder: (ctx, _) => SizedBox(
          height: MediaQuery.sizeOf(ctx).height * 0.78,
          child: Column(
            children: [
              const SizedBox(height: 10),
              Container(
                width: 42,
                height: 4,
                decoration: BoxDecoration(
                  color: palette.textMuted.withValues(alpha: 0.4),
                  borderRadius: BorderRadius.circular(999),
                ),
              ),
              const SizedBox(height: 4),
              Expanded(
                child: GeminiLiveScreen(
                  controller: widget.controller,
                  palette: palette,
                  compactSheet: true,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  // 5 primary phone bottom navigation tabs matching the 8 approved Nano Banana designs:
  // 0: چت (index 0), 1: کلاس‌ها (index 2), 2: آزمون‌ها (index 3), 3: جمنای (index 4), 4: تنظیمات (index 6)
  // Secondary full screens: index 1 (اتصال و کنترل هوشمند), index 5 (گزارشات ربات)
  static const List<int> _bottomTabTargets = [0, 2, 3, 4, 6];

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.controller,
      builder: (context, _) {
        final c = widget.controller;
        final p = AppPalette.resolve(
          isDark: c.settings.isDark,
          accentTheme: c.settings.accentTheme,
        );

        SystemChrome.setSystemUIOverlayStyle(SystemUiOverlayStyle(
          statusBarColor: Colors.transparent,
          statusBarIconBrightness: p.isDark ? Brightness.light : Brightness.dark,
          systemNavigationBarColor: p.navBg,
          systemNavigationBarIconBrightness: p.isDark ? Brightness.light : Brightness.dark,
        ));

        final body = _buildActivePage(c, p);

        return PopScope(
          canPop: c.currentTabIndex == 0,
          onPopInvokedWithResult: (didPop, _) {
            if (didPop) return;
            if (c.currentTabIndex == 1) {
              c.selectTab(0);
            } else if (c.currentTabIndex == 5) {
              c.selectTab(6);
            } else {
              c.selectTab(0);
            }
          },
          child: LayoutBuilder(
            builder: (context, constraints) {
              final isWide = constraints.maxWidth >= 720;

              return AmbientBackdrop(
                palette: p,
                child: Scaffold(
                  backgroundColor: Colors.transparent,
                  body: SafeArea(
                    bottom: false,
                    child: isWide
                        ? Row(
                            children: [
                              _buildWideRail(c, p),
                              VerticalDivider(width: 1, color: p.hairline),
                              Expanded(child: body),
                            ],
                          )
                        : body,
                  ),
                  bottomNavigationBar: isWide ? null : _buildCustomBottomBar(c, p),
                ),
              );
            },
          ),
        );
      },
    );
  }

  Widget _buildActivePage(AppController c, AppPalette p) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 180),
      switchInCurve: Curves.easeOutCubic,
      switchOutCurve: Curves.easeInCubic,
      child: KeyedSubtree(
        key: ValueKey<int>(c.currentTabIndex),
        child: switch (c.currentTabIndex) {
          0 => LiveChatScreen(
              controller: c,
              palette: p,
              onOpenGeminiQuick: () => _openGeminiMiniSheet(p),
              onOpenConnection: () => c.selectTab(1),
            ),
          1 => ConnectionScreen(
              controller: c,
              palette: p,
              onBack: () => c.selectTab(0),
            ),
          2 => AutomationScreen(
              controller: c,
              palette: p,
              onOpenReports: () => c.selectTab(5),
            ),
          3 => QuizzesScreen(
              controller: c,
              palette: p,
              onOpenGeminiMiniSheet: () => _openGeminiMiniSheet(p),
            ),
          4 => GeminiLiveScreen(
              controller: c,
              palette: p,
            ),
          5 => ReportsScreen(
              controller: c,
              palette: p,
              onBack: () => c.selectTab(6),
            ),
          _ => SettingsScreen(
              controller: c,
              palette: p,
              onOpenReports: () => c.selectTab(5),
            ),
        },
      ),
    );
  }

  /// Sleek frosted glass 5-tab bottom bar matching our Nano Banana mockups:
  /// Glowing rounded golden pill halo behind active icon, crisp short Persian labels,
  /// zero clunky Material 3 default bubbles.
  Widget _buildCustomBottomBar(AppController c, AppPalette p) {
    final activeIdx = switch (c.currentTabIndex) {
      0 || 1 => 0,
      2 => 1,
      3 => 2,
      4 => 3,
      _ => 4,
    };

    final items = <({IconData icon, IconData activeIcon, String label, int badge})>[
      (
        icon: Icons.chat_bubble_outline_rounded,
        activeIcon: Icons.chat_bubble_rounded,
        label: 'چت',
        badge: c.runtimes.values.fold<int>(0, (sum, r) => sum + r.unreadCount),
      ),
      (
        icon: Icons.ondemand_video_outlined,
        activeIcon: Icons.ondemand_video_rounded,
        label: 'کلاس‌ها',
        badge: 0,
      ),
      (
        icon: Icons.assignment_outlined,
        activeIcon: Icons.assignment_rounded,
        label: 'آزمون‌ها',
        badge: 0,
      ),
      (
        icon: Icons.auto_awesome_outlined,
        activeIcon: Icons.auto_awesome_rounded,
        label: 'جمنای',
        badge: 0,
      ),
      (
        icon: Icons.settings_outlined,
        activeIcon: Icons.settings_rounded,
        label: 'تنظیمات',
        badge: c.permissions.grantedCount < 4 ? 1 : 0,
      ),
    ];

    return Container(
      decoration: BoxDecoration(
        color: p.navBg,
        border: Border(top: BorderSide(color: p.cardBorder)),
      ),
      child: SafeArea(
        top: false,
        child: SizedBox(
          height: 64,
          child: Row(
            children: List.generate(items.length, (i) {
              final item = items[i];
              final sel = i == activeIdx;
              return Expanded(
                child: InkWell(
                  onTap: () {
                    HapticFeedback.selectionClick();
                    c.selectTab(_bottomTabTargets[i]);
                  },
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Stack(
                        clipBehavior: Clip.none,
                        children: [
                          AnimatedContainer(
                            duration: const Duration(milliseconds: 200),
                            curve: Curves.easeOutCubic,
                            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 5),
                            decoration: BoxDecoration(
                              color: sel ? p.accentBg : Colors.transparent,
                              borderRadius: BorderRadius.circular(999),
                              border: sel
                                  ? Border.all(color: p.accentBorder.withValues(alpha: 0.7))
                                  : null,
                              boxShadow: sel
                                  ? [
                                      BoxShadow(
                                        color: p.accentGlow,
                                        blurRadius: 14,
                                        spreadRadius: -2,
                                      ),
                                    ]
                                  : null,
                            ),
                            child: Icon(
                              sel ? item.activeIcon : item.icon,
                              size: 22,
                              color: sel ? p.accent : p.textMuted,
                            ),
                          ),
                          if (item.badge > 0)
                            Positioned(
                              top: 0,
                              left: 8,
                              child: Container(
                                width: 8,
                                height: 8,
                                decoration: BoxDecoration(
                                  color: i == 4 ? p.warn : p.danger,
                                  shape: BoxShape.circle,
                                ),
                              ),
                            ),
                        ],
                      ),
                      const SizedBox(height: 3),
                      Text(
                        item.label,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: sel ? p.accent : p.textMuted,
                          fontSize: 11,
                          fontWeight: sel ? FontWeight.w800 : FontWeight.w600,
                        ),
                      ),
                    ],
                  ),
                ),
              );
            }),
          ),
        ),
      ),
    );
  }

  Widget _buildWideRail(AppController c, AppPalette p) {
    return NavigationRail(
      backgroundColor: p.navBg,
      selectedIndex: c.currentTabIndex,
      onDestinationSelected: (i) {
        HapticFeedback.selectionClick();
        c.selectTab(i);
      },
      labelType: NavigationRailLabelType.all,
      indicatorColor: p.accentBg,
      selectedIconTheme: IconThemeData(color: p.accent),
      unselectedIconTheme: IconThemeData(color: p.textMuted),
      selectedLabelTextStyle: TextStyle(color: p.accentSoft, fontSize: 11.5, fontWeight: FontWeight.w800),
      unselectedLabelTextStyle: TextStyle(color: p.textMuted, fontSize: 11),
      leading: Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: BrandLogoBadge(palette: p, size: 40),
      ),
      destinations: const [
        NavigationRailDestination(icon: Icon(Icons.chat_bubble_rounded), label: Text('چت')),
        NavigationRailDestination(icon: Icon(Icons.tune_rounded), label: Text('اتصال')),
        NavigationRailDestination(icon: Icon(Icons.ondemand_video_rounded), label: Text('کلاس‌ها')),
        NavigationRailDestination(icon: Icon(Icons.assignment_rounded), label: Text('آزمون‌ها')),
        NavigationRailDestination(icon: Icon(Icons.auto_awesome_rounded), label: Text('جمنای')),
        NavigationRailDestination(icon: Icon(Icons.analytics_rounded), label: Text('گزارشات')),
        NavigationRailDestination(icon: Icon(Icons.settings_rounded), label: Text('تنظیمات')),
      ],
    );
  }
}
