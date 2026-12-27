import 'package:flutter/material.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 7: Bot & Class Attendance Reports with big golden KPI tiles,
/// account bottom-sheet filter, export sheet (TXT/JSON), and crisp session cards.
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
        final hay = '${s.displayTitle} ${s.accountLabel} ${s.jalaliFull} ${s.roomTitle}'.toLowerCase();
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
        // 1. Clean Purpose-Built Header (zero title truncation even at 320px)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: Row(
            children: [
              FrostedIconButton(
                palette: p,
                icon: Icons.arrow_forward_rounded,
                tooltip: 'بازگشت',
                size: 40,
                onTap: widget.onBack,
              ),
              const SizedBox(width: 10),
              BrandLogoBadge(palette: p, size: 36),
              const SizedBox(width: 9),
              Expanded(
                child: Text(
                  'گزارشات ربات',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: p.textPrimary, fontSize: 17, fontWeight: FontWeight.w800),
                ),
              ),
              GlassPillButton(
                palette: p,
                height: 36,
                label: 'خروجی',
                icon: Icons.ios_share_rounded,
                onPressed: filtered.isEmpty ? null : () => _showExportSheet(c, p, filtered),
              ),
            ],
          ),
        ),

        // 2. Search + Account Filter Row
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  onChanged: (v) => setState(() => _search = v),
                  decoration: InputDecoration(
                    hintText: 'جستجو در کلاس‌ها یا تاریخ...',
                    prefixIcon: Icon(Icons.search_rounded, size: 20, color: p.textMuted),
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(14),
                      borderSide: BorderSide(color: p.cardBorder),
                    ),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              GlassPillButton(
                palette: p,
                height: 44,
                radius: 14,
                active: _accountFilter.isNotEmpty,
                label: filterLabel,
                icon: Icons.keyboard_arrow_down_rounded,
                onPressed: () => _pickAccountFilter(c, p),
              ),
            ],
          ),
        ),

        // 3. 2x2 Big-Gold KPI Grid + Session Cards
        Expanded(
          child: ListView.builder(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
            itemCount: filtered.length + 1,
            itemBuilder: (ctx, idx) {
              if (idx == 0) {
                return Column(
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: _HeroKpiCard(
                            palette: p,
                            value: '${toPersianDigits(stats.totalSessions)} جلسه',
                            label: 'کل کلاس‌ها',
                            icon: Icons.calendar_today_rounded,
                          ),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: _HeroKpiCard(
                            palette: p,
                            value: durationHero,
                            label: 'مدت حضور',
                            icon: Icons.schedule_rounded,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        Expanded(
                          child: _HeroKpiCard(
                            palette: p,
                            value: '${toPersianDigits(stats.botMsgs)} پیام',
                            label: 'ارسالی ربات',
                            icon: Icons.smart_toy_outlined,
                          ),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: _HeroKpiCard(
                            palette: p,
                            value: '${toPersianDigits(c.allRuntimes.length)} اکانت',
                            label: 'اکانت فعال',
                            icon: Icons.people_outline_rounded,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),
                    if (filtered.isEmpty)
                      GlassCard(
                        palette: p,
                        padding: const EdgeInsets.all(22),
                        child: Text(
                          'هنوز جلسه‌ای ثبت نشده است. به‌محض اتصال به کلاس، حضور و پیام‌های ربات به‌صورت خودکار اینجا ثبت می‌شوند.',
                          textAlign: TextAlign.center,
                          style: TextStyle(color: p.textSecondary, fontSize: 12.5, height: 1.55),
                        ),
                      ),
                  ],
                );
              }

              final s = filtered[idx - 1];
              return Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: _ReportSessionCard(
                  session: s,
                  palette: p,
                  onDelete: () {
                    c.reportsRepo.deleteSession(s.id);
                    setState(() {});
                  },
                ),
              );
            },
          ),
        ),
      ],
    );
  }
}

class _HeroKpiCard extends StatelessWidget {
  const _HeroKpiCard({
    required this.palette,
    required this.value,
    required this.label,
    required this.icon,
  });

  final AppPalette palette;
  final String value;
  final String label;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    return GlassCard(
      palette: palette,
      radius: 18,
      padding: const EdgeInsets.all(14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Align(
            alignment: AlignmentDirectional.centerEnd,
            child: Icon(icon, size: 20, color: palette.textMuted),
          ),
          const SizedBox(height: 8),
          Text(
            value,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              color: palette.accent,
              fontSize: 21,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            label,
            style: TextStyle(color: palette.textSecondary, fontSize: 12, fontWeight: FontWeight.w600),
          ),
        ],
      ),
    );
  }
}

class _ReportSessionCard extends StatelessWidget {
  const _ReportSessionCard({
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
    final nowEp = DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;
    final durSecs = isActive
        ? (nowEp - session.joinEpochSec).clamp(0.0, 86400.0)
        : (session.durationSecs ?? 0.0);
    final durMins = (durSecs / 60).round();

    final hasGreeting = session.sentMessages.any((m) => m.kind == 'greeting');
    final repeatMsgs = session.sentMessages.where((m) => m.kind == 'auto_repeat').length;

    return GlassCard(
      palette: palette,
      radius: 18,
      padding: const EdgeInsets.all(14),
      borderColor: isActive ? palette.successBorder : null,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              StatusPill(
                label: session.accountLabel.isNotEmpty ? session.accountLabel : 'اکانت ۱',
                color: palette.success,
                bgColor: palette.successBg,
                showDot: true,
                compact: true,
              ),
              const Spacer(),
              StatusPill(
                label: isActive ? 'در حال برگزاری' : '${toPersianDigits(durMins)} دقیقه',
                color: isActive ? palette.success : palette.textSecondary,
                bgColor: isActive ? palette.successBg : palette.inputBg,
                compact: true,
              ),
              if (!isActive) ...[
                const SizedBox(width: 4),
                InkWell(
                  borderRadius: BorderRadius.circular(8),
                  onTap: onDelete,
                  child: Padding(
                    padding: const EdgeInsets.all(4),
                    child: Icon(Icons.delete_outline_rounded, size: 17, color: palette.textMuted),
                  ),
                ),
              ],
            ],
          ),
          const SizedBox(height: 9),
          Text(
            session.displayTitle,
            style: TextStyle(color: palette.textPrimary, fontSize: 15.5, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 5),
          Row(
            children: [
              Icon(Icons.event_rounded, size: 14, color: palette.textMuted),
              const SizedBox(width: 5),
              Expanded(
                child: Text(
                  '${session.jalaliFull}  •  ${toPersianDigits(session.joinTime.substring(0, 5))}'
                  '${session.leaveTime.length >= 5 ? ' تا ${toPersianDigits(session.leaveTime.substring(0, 5))}' : ''}',
                  style: TextStyle(color: palette.textSecondary, fontSize: 12),
                ),
              ),
            ],
          ),
          if (hasGreeting || repeatMsgs > 0) ...[
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                if (hasGreeting)
                  StatusPill(
                    label: 'پیام ورود ✓',
                    color: palette.success,
                    bgColor: palette.successBg,
                    compact: true,
                  ),
                if (repeatMsgs > 0)
                  StatusPill(
                    label: '${toPersianDigits(repeatMsgs)} تکرار خودکار',
                    color: palette.accentSoft,
                    bgColor: palette.accentBg,
                    compact: true,
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
