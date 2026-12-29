import 'package:flutter/material.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 8: Bot & Attendance Reports — Obsidian Calm & Solar Gold minimalist redesign.
/// Features borderless header, single-row search + account filter, unified 3-column KPI strip
/// with vertical hairlines, and grouped chronological session list with clean inline metadata.
class ReportsScreen extends StatefulWidget {
  const ReportsScreen({
    super.key,
    required this.controller,
    required this.palette,
    required this.onBack,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onBack;

  @override
  State<ReportsScreen> createState() => _ReportsScreenState();
}

class _ReportsScreenState extends State<ReportsScreen> {
  String _accountFilter = '';
  String _search = '';

  Future<void> _pickAccountFilter(AppController c, AppPalette p) async {
    final chosen = await showFrostedPickerSheet<String>(
      context: context,
      palette: p,
      title: 'فیلتر گزارش بر اساس اکانت',
      selectedValue: _accountFilter,
      options: [
        const (value: '', label: 'همه اکانت‌ها', subtitle: 'نمایش مجموع آمار و همه کلاس‌ها'),
        for (final a in c.settings.accounts)
          (value: a.id, label: a.label, subtitle: a.studentName.isNotEmpty ? a.studentName : null),
      ],
    );
    if (chosen != null) setState(() => _accountFilter = chosen);
  }

  Future<void> _showExportSheet(
    AppController c,
    AppPalette p,
    List<BotReportSession> items,
  ) async {
    final format = await showFrostedPickerSheet<String>(
      context: context,
      palette: p,
      title: 'خروجی و اشتراک‌گذاری گزارشات',
      selectedValue: 'txt',
      options: const [
        (value: 'txt', label: 'فایل متنی خوانا (TXT)', subtitle: 'مناسب برای مطالعه و ارسال در پیام‌رسان‌ها'),
        (value: 'json', label: 'فایل ساختاریافته (JSON)', subtitle: 'پشتیبان کامل داده‌ها'),
      ],
    );
    if (format == 'txt') {
      await c.platform.shareTextFile(
        fileName: 'makehazerim_reports.txt',
        content: c.reportsRepo.exportText(items),
        mimeType: 'text/plain',
      );
    } else if (format == 'json') {
      await c.platform.shareTextFile(
        fileName: 'makehazerim_reports.json',
        content: c.reportsRepo.exportJson(items),
        mimeType: 'application/json',
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = widget.palette;
    final stats = c.reportsRepo.computeStats(accountIdFilter: _accountFilter);

    final filtered = c.reportsRepo.sessions.where((s) {
      if (_accountFilter.isNotEmpty && s.accountId != _accountFilter) return false;
      if (_search.trim().isNotEmpty) {
        final q = _search.trim().toLowerCase();
        final hay =
            '${s.displayTitle} ${s.accountLabel} ${s.jalaliFull} ${s.roomTitle}'.toLowerCase();
        if (!hay.contains(q)) return false;
      }
      return true;
    }).toList();

    final filterLabel = _accountFilter.isEmpty
        ? 'همه اکانت‌ها'
        : (c.settings.accounts.where((a) => a.id == _accountFilter).firstOrNull?.label ?? 'اکانت');

    final hoursTotal = (stats.totalSecs / 3600).floor();
    final minsTotal = ((stats.totalSecs % 3600) / 60).round();
    final durationHero = hoursTotal > 0
        ? '${toPersianDigits(hoursTotal)} ساعت'
        : '${toPersianDigits(minsTotal)} دقیقه';

    return Column(
      children: [
        // 1. Borderless Header
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
          child: Row(
            children: [
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: Icons.arrow_forward_rounded,
                tooltip: 'بازگشت',
                size: 38,
                onTap: widget.onBack,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  'گزارشات حضور و ربات',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 17,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              FrostedIconButton(
                palette: p,
                icon: Icons.ios_share_rounded,
                tooltip: 'خروجی و اشتراک‌گذاری گزارشات',
                size: 38,
                onTap: () {
                  if (filtered.isEmpty) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('هنوز گزارشی برای خروجی ثبت نشده است.')),
                    );
                  } else {
                    _showExportSheet(c, p, filtered);
                  }
                },
              ),
            ],
          ),
        ),

        // 2. Clean Search + Account Filter Row
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  onChanged: (v) => setState(() => _search = v),
                  decoration: InputDecoration(
                    hintText: 'جستجو در کلاس یا تاریخ...',
                    fillColor: p.cardBg,
                    prefixIcon: Icon(Icons.search_rounded, size: 19, color: p.textMuted),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              GlassPillButton(
                palette: p,
                height: 44,
                radius: 13,
                bgColor: p.cardBg,
                active: _accountFilter.isNotEmpty,
                label: filterLabel,
                icon: Icons.keyboard_arrow_down_rounded,
                onPressed: () => _pickAccountFilter(c, p),
              ),
            ],
          ),
        ),

        // 3. Unified 3-Column KPI Strip + Grouped Sessions List
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 28),
            children: [
              GlassCard(
                palette: p,
                padding: const EdgeInsets.symmetric(vertical: 16, horizontal: 8),
                child: IntrinsicHeight(
                  child: Row(
                    children: [
                      Expanded(
                        child: _KpiColumn(
                          value: toPersianDigits(stats.totalSessions),
                          label: 'جلسه حضور',
                          valueColor: p.accent,
                          labelColor: p.textMuted,
                        ),
                      ),
                      VerticalDivider(width: 1, thickness: 1, color: p.hairline),
                      Expanded(
                        child: _KpiColumn(
                          value: durationHero,
                          label: 'مدت کلاس‌ها',
                          valueColor: p.textPrimary,
                          labelColor: p.textMuted,
                        ),
                      ),
                      VerticalDivider(width: 1, thickness: 1, color: p.hairline),
                      Expanded(
                        child: _KpiColumn(
                          value: toPersianDigits(stats.botMsgs),
                          label: 'پیام ربات',
                          valueColor: p.textPrimary,
                          labelColor: p.textMuted,
                        ),
                      ),
                    ],
                  ),
                ),
              ),

              const SizedBox(height: 20),

              Text(
                'جلسات اخیر',
                style: TextStyle(
                  color: p.textSecondary,
                  fontSize: 13.5,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 10),

              if (filtered.isEmpty)
                GlassCard(
                  palette: p,
                  padding: const EdgeInsets.all(22),
                  child: Text(
                    'هنوز جلسه‌ای ثبت نشده است. به‌محض اتصال به کلاس، حضور و پیام‌های ربات به‌صورت خودکار اینجا ثبت می‌شوند.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: p.textSecondary, fontSize: 12.5, height: 1.55),
                  ),
                )
              else
                GlassCard(
                  palette: p,
                  padding: EdgeInsets.zero,
                  child: Column(
                    children: List.generate(filtered.length, (i) {
                      final s = filtered[i];
                      return Column(
                        children: [
                          if (i > 0)
                            Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),
                          _GroupedSessionRow(
                            session: s,
                            palette: p,
                            onDelete: () {
                              c.reportsRepo.deleteSession(s.id);
                              setState(() {});
                            },
                          ),
                        ],
                      );
                    }),
                  ),
                ),
              const SizedBox(height: 16),
              DeveloperSiteFooter(
                palette: p,
                compact: true,
                onTap: () => c.platform.openUrl(developerSiteUrl),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _KpiColumn extends StatelessWidget {
  const _KpiColumn({
    required this.value,
    required this.label,
    required this.valueColor,
    required this.labelColor,
  });

  final String value;
  final String label;
  final Color valueColor;
  final Color labelColor;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 6),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              value,
              maxLines: 1,
              style: TextStyle(
                color: valueColor,
                fontSize: 21,
                fontWeight: FontWeight.w800,
              ),
            ),
          ),
          const SizedBox(height: 4),
          Text(
            label,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(color: labelColor, fontSize: 11.5, fontWeight: FontWeight.w600),
          ),
        ],
      ),
    );
  }
}

class _GroupedSessionRow extends StatelessWidget {
  const _GroupedSessionRow({
    required this.session,
    required this.palette,
    required this.onDelete,
  });

  final BotReportSession session;
  final AppPalette palette;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final isActive = session.status == 'active';
    final isAuto = session.entryMode == 'auto';
    final nowEp = DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;
    final durSecs = isActive
        ? (nowEp - session.joinEpochSec).clamp(0.0, 86400.0)
        : (session.durationSecs ?? 0.0);
    final durMins = (durSecs / 60).round();

    final joinShort = session.joinTime.length >= 5 ? session.joinTime.substring(0, 5) : session.joinTime;
    final leaveShort =
        session.leaveTime.length >= 5 ? session.leaveTime.substring(0, 5) : '';
    final timeRange = leaveShort.isNotEmpty
        ? '${toPersianDigits(joinShort)} تا ${toPersianDigits(leaveShort)}'
        : toPersianDigits(joinShort);
    final durText = isActive ? 'در حال برگزاری' : '${toPersianDigits(durMins)} دقیقه';

    final hasGreeting = session.sentMessages.any((m) => m.kind == 'greeting');
    final repeatMsgs = session.sentMessages.where((m) => m.kind == 'auto_repeat').length;

    final metaParts = <String>[
      session.accountLabel.isNotEmpty ? session.accountLabel : 'اکانت ۱',
      isAuto ? 'ورود خودکار' : 'ورود دستی',
      if (hasGreeting) 'پیام ورود',
      if (repeatMsgs > 0) '${toPersianDigits(repeatMsgs)} تکرار خودکار',
    ];

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    if (isAuto || isActive) ...[
                      Container(
                        width: 7,
                        height: 7,
                        decoration: BoxDecoration(
                          color: palette.success,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 8),
                    ],
                    Expanded(
                      child: Text(
                        session.displayTitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: palette.textPrimary,
                          fontSize: 14.5,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 5),
                Text(
                  '${session.jalaliFull}  •  $timeRange  •  $durText',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: palette.textSecondary, fontSize: 12),
                ),
                const SizedBox(height: 4),
                Text(
                  metaParts.join('  •  '),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: palette.textMuted, fontSize: 11.5),
                ),
              ],
            ),
          ),
          if (!isActive) ...[
            const SizedBox(width: 8),
            InkWell(
              borderRadius: BorderRadius.circular(8),
              onTap: onDelete,
              child: Padding(
                padding: const EdgeInsets.all(6),
                child: Icon(Icons.delete_outline_rounded, size: 18, color: palette.textMuted),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
