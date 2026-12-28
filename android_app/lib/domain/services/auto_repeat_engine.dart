import '../../core/utils/persian_utils.dart';

final RegExp _urlRe = RegExp(r'https?://\S+|www\.\S+', caseSensitive: false);
final RegExp _multiSpaceRe = RegExp(r'\s+');
final RegExp _edgePunctRe = RegExp(
  r'''^[.,!؟?،؛;:\-_~"'`()\[\]{}«»]+|[.,!؟?،؛;:\-_~"'`()\[\]{}«»]+$''',
);
final RegExp _diacriticsRe = RegExp(r'[\u064b-\u065f\u0670]');

const Map<String, String> _persianNumberWords = <String, String>{
  'صفر': '0',
  'یک': '1',
  'يك': '1',
  'دو': '2',
  'سه': '3',
  'چهار': '4',
  'پنج': '5',
  'شش': '6',
  'شیش': '6',
  'هفت': '7',
  'هشت': '8',
  'نه': '9',
  'ده': '10',
};

final RegExp _faAttendanceCueRe = RegExp(
  r'(?:آنلاین|انلاین|حاضر|حضور|غیاب|صدا|هستید|هستین|هست|چت|بچه\s*ها|دانشجو)',
);
final RegExp _faSendVerbRe = RegExp(
  r'(?:بفرست|ارسال|بنویس|بزن|بذار|بگذار|تایپ|بگ[وی]|ثبت|کامنت)',
);
final RegExp _faNumPromptRe = RegExp(
  r'''(?:عدد|شماره|رقم)\s*["«'(]?\s*(\d{1,4}|صفر|یک|دو|سه|چهار|پنج|شش|شیش|هفت|هشت|نه|ده)\s*["»')]?''',
);
final RegExp _faDirectTokenBeforeVerbRe = RegExp(
  r'''(?:^|\s)["«']?(\d{1,4}|\+|حاضر|حاضرم|بله)["»']?\s*(?:رو|را)?\s*(?:بفرست|ارسال|بنویس|بزن|بذار|بگذار|تایپ|بگ)''',
);
final RegExp _faVerbThenTokenRe = RegExp(
  r'''(?:بفرست(?:ید|ین|ه)?|بنویس(?:ید|ین|ه)?|بزن(?:ید|ین|ه)?|بذار(?:ید|ین|ه)?|بگذار(?:ید|ین|ه)?|تایپ\s*کن(?:ید|ین|ه)?|بگ(?:ید|ین|وید))\s*[:：]?\s*["«']?(\d{1,4}|\+|حاضر|حاضرم|بله)["»']?(?:\s|$|[.!؟،])''',
);

final RegExp _enAttendanceCueRe = RegExp(
  r'\b(?:online|here|present|attend(?:ance)?|class|chat|listen(?:ing)?|hear|alive|ready)\b',
  caseSensitive: false,
);
final RegExp _enPromptActionRe = RegExp(
  r'''\b(?:put|type|send|write|enter|drop|post|comment|reply(?:\s+with)?)\s+(?:the\s+)?(?:number\s+|num\s+|no\.?\s+|#\s*)?["'«]?([0-9]{1,4}|present|here|yes|ok|\+)["'»]?(?:\s|$|[.,!?])''',
  caseSensitive: false,
);

String _cleanReplyCandidate(String text) {
  final clean = text.trim().replaceAll(_multiSpaceRe, ' ');
  final stripped = clean.replaceAll(_edgePunctRe, '').trim();
  final result = stripped.isNotEmpty ? stripped : clean;
  return result.length > 1024 ? result.substring(0, 1024) : result;
}

/// Detect an explicit Persian or English attendance prompt in chat and extract
/// the requested reply token (e.g. "2" from "if u r online put number 2" or
/// "اگر آنلاین هستید عدد ۲ بفرستید").
String? detectAttendancePrompt(String rawText) {
  final text = rawText.trim();
  if (text.isEmpty || text.length > 260 || _urlRe.hasMatch(text)) {
    return null;
  }

  final norm = toAsciiDigits(text)
      .replaceAll(_diacriticsRe, '')
      .replaceAll('ي', 'ی')
      .replaceAll('ى', 'ی')
      .replaceAll('ئ', 'ی')
      .replaceAll('ك', 'ک')
      .replaceAll('ة', 'ه')
      .replaceAll('\u200c', ' ')
      .replaceAll('\u0640', '')
      .replaceAll(_multiSpaceRe, ' ')
      .trim();

  // 1) Persian explicit number prompt: "عدد ۲ بفرستید", "اگر آنلاین هستید عدد 2 بذارید"
  if (_faSendVerbRe.hasMatch(norm) || _faAttendanceCueRe.hasMatch(norm)) {
    final m = _faNumPromptRe.firstMatch(norm);
    if (m != null) {
      final rawTok = (m.group(1) ?? '').trim();
      if (rawTok.isNotEmpty) {
        return _persianNumberWords[rawTok] ?? rawTok;
      }
    }
  }

  // 2) Persian cue + send verb + short token: "اگر آنلاین هستید 2 بفرستید" / "حاضر بزنید"
  if (_faAttendanceCueRe.hasMatch(norm) && _faSendVerbRe.hasMatch(norm)) {
    final m = _faDirectTokenBeforeVerbRe.firstMatch(norm) ??
        _faVerbThenTokenRe.firstMatch(norm);
    if (m != null) {
      final rawTok = (m.group(1) ?? '').trim();
      if (rawTok.isNotEmpty) {
        return _persianNumberWords[rawTok] ?? rawTok;
      }
    }
  }

  // 3) English attendance prompt: "if u r online put number 2", "type present if you're here"
  if (_enAttendanceCueRe.hasMatch(norm)) {
    final m = _enPromptActionRe.firstMatch(norm);
    if (m != null) {
      final rawTok = (m.group(1) ?? '').trim();
      if (rawTok.isNotEmpty) return rawTok;
    }
  }

  return null;
}

/// Tracks repeated public chat messages inside a sliding window with a global cooldown.
/// Behavioral mirror of Python `RepeatDetector` in chat_watcher.py.
class RepeatDetector {
  RepeatDetector({
    this.enabled = false,
    int threshold = 3,
    double windowSeconds = 60.0,
    double cooldownSeconds = 120.0,
    this.distinctUsers = true,
  })  : threshold = threshold < 2 ? 2 : threshold,
        windowSeconds = windowSeconds < 5.0 ? 5.0 : windowSeconds,
        cooldownSeconds = cooldownSeconds < 0.0 ? 0.0 : cooldownSeconds;

  bool enabled;
  int threshold;
  double windowSeconds;
  double cooldownSeconds;
  bool distinctUsers;

  final Map<String, List<({double ts, String sender, String variant})>> _hits = {};
  final Map<String, double> _selfSent = {};
  double? _lastSentAt;

  void configure({
    required bool enabled,
    required int threshold,
    required double windowSeconds,
    required double cooldownSeconds,
    required bool distinctUsers,
  }) {
    this.enabled = enabled;
    this.threshold = threshold < 2 ? 2 : threshold;
    this.windowSeconds = windowSeconds < 5.0 ? 5.0 : windowSeconds;
    this.cooldownSeconds = cooldownSeconds < 0.0 ? 0.0 : cooldownSeconds;
    this.distinctUsers = distinctUsers;
  }

  void reset() {
    _hits.clear();
    _selfSent.clear();
    _lastSentAt = null;
  }

  void _pruneStale(double ts) {
    final cutoff = ts - windowSeconds;
    if (_hits.length > 64) {
      _hits.removeWhere((_, vals) => vals.isEmpty || vals.last.ts < cutoff);
    }
    if (_selfSent.isNotEmpty) {
      final selfCutoff = ts - (windowSeconds > cooldownSeconds ? windowSeconds : cooldownSeconds);
      _selfSent.removeWhere((_, t) => t < selfCutoff);
    }
  }

  bool _inCooldown(double ts) =>
      _lastSentAt != null && (ts - _lastSentAt!) < cooldownSeconds;

  bool _alreadySelfSent(String bucket, double ts) {
    final sentAt = _selfSent[bucket];
    if (sentAt == null) return false;
    final suppressWindow = windowSeconds > cooldownSeconds ? windowSeconds : cooldownSeconds;
    return (ts - sentAt) < suppressWindow;
  }

  /// Record a user-sent message so the bot does not send a duplicate for the same prompt.
  void markSelfSent({
    required String podId,
    required String rawText,
    double? nowSeconds,
  }) {
    final norm = normalizeChatText(rawText.trim());
    if (norm.isEmpty) return;
    final ts = nowSeconds ?? (DateTime.now().millisecondsSinceEpoch / 1000.0);
    final bucket = '$podId|$norm';
    _selfSent[bucket] = ts;
    _hits.remove(bucket);
  }

  String _pickConsensusText(List<({double ts, String sender, String variant})> entries) {
    final counts = <String, int>{};
    final lastSeen = <String, double>{};
    for (final e in entries) {
      counts[e.variant] = (counts[e.variant] ?? 0) + 1;
      lastSeen[e.variant] = e.ts;
    }
    var best = entries.last.variant;
    var bestCount = -1;
    var bestLen = 1 << 30;
    var bestTs = -1.0;
    counts.forEach((variant, count) {
      final vLen = variant.length;
      final vTs = lastSeen[variant] ?? 0.0;
      final isBetter = count > bestCount ||
          (count == bestCount && vLen < bestLen) ||
          (count == bestCount && vLen == bestLen && vTs > bestTs);
      if (isBetter) {
        best = variant;
        bestCount = count;
        bestLen = vLen;
        bestTs = vTs;
      }
    });
    return best.length > 1024 ? best.substring(0, 1024) : best;
  }

  /// Handle an attendance prompt token extracted from a chat message.
  /// If [isPrivileged] is true (host/presenter), triggers immediately; otherwise
  /// seeds 1 vote so classmate replies confirm it faster without trusting trolls.
  String? seedPrompt({
    required String podId,
    required String token,
    required String senderKey,
    bool isPrivileged = false,
    double? nowSeconds,
  }) {
    if (!enabled) return null;
    final clean = _cleanReplyCandidate(token);
    if (clean.isEmpty) return null;
    final norm = normalizeChatText(clean);
    if (norm.isEmpty) return null;

    final ts = nowSeconds ?? (DateTime.now().millisecondsSinceEpoch / 1000.0);
    _pruneStale(ts);
    final bucket = '$podId|$norm';

    if (_inCooldown(ts) || _alreadySelfSent(bucket, ts)) {
      return null;
    }

    if (isPrivileged) {
      _hits.clear();
      _lastSentAt = ts;
      _selfSent[bucket] = ts;
      return clean;
    }

    final cutoff = ts - windowSeconds;
    final existing = (_hits[bucket] ?? const <({double ts, String sender, String variant})>[])
        .where((e) => e.ts >= cutoff)
        .toList();
    existing.add((
      ts: ts,
      sender: 'prompt:${senderKey.isEmpty ? 'unknown' : senderKey}',
      variant: clean,
    ));
    _hits[bucket] = existing;
    return null;
  }

  /// Record a live public message. Returns the clean text to auto-send if threshold is hit.
  String? record({
    required String podId,
    required String rawText,
    required String senderKey,
    double? nowSeconds,
  }) {
    if (!enabled) return null;
    final clean = _cleanReplyCandidate(rawText);
    if (clean.isEmpty || _urlRe.hasMatch(clean)) return null;
    final norm = normalizeChatText(clean);
    if (norm.isEmpty) return null;

    final ts = nowSeconds ?? (DateTime.now().millisecondsSinceEpoch / 1000.0);
    _pruneStale(ts);
    final bucket = '$podId|$norm';

    if (_inCooldown(ts) || _alreadySelfSent(bucket, ts)) {
      return null;
    }

    final cutoff = ts - windowSeconds;
    final existing = (_hits[bucket] ?? const <({double ts, String sender, String variant})>[])
        .where((e) => e.ts >= cutoff)
        .toList();
    existing.add((
      ts: ts,
      sender: senderKey.isEmpty ? 'unknown' : senderKey,
      variant: clean,
    ));
    _hits[bucket] = existing;

    final count = distinctUsers
        ? existing.map((e) => e.sender).toSet().length
        : existing.length;

    if (count >= threshold) {
      final reply = _pickConsensusText(existing);
      _hits.clear();
      _lastSentAt = ts;
      _selfSent[bucket] = ts;
      return reply;
    }
    return null;
  }
}
