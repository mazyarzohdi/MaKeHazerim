import '../../core/utils/persian_utils.dart';

/// Tracks repeated public chat messages inside a sliding window with a global cooldown.
/// Exact behavioral port of Python `RepeatDetector` in chat_watcher.py.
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

  final Map<String, List<({double ts, String sender, String raw})>> _hits = {};
  double? _lastSentAt;
  Map<String, dynamic> lastStatus = <String, dynamic>{};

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
    _lastSentAt = null;
    lastStatus = <String, dynamic>{};
  }

  double cooldownRemaining({double? nowSeconds}) {
    if (_lastSentAt == null || cooldownSeconds <= 0) return 0.0;
    final ts = nowSeconds ?? (DateTime.now().millisecondsSinceEpoch / 1000.0);
    final rem = cooldownSeconds - (ts - _lastSentAt!);
    return rem > 0 ? rem : 0.0;
  }

  static String _pickBestReplyText(List<({double ts, String sender, String raw})> entries) {
    final candidates = entries.map((e) => e.raw).where((r) => r.isNotEmpty).toList();
    if (candidates.isEmpty) return '';
    candidates.sort((a, b) {
      final lenCmp = a.length.compareTo(b.length);
      return lenCmp != 0 ? lenCmp : a.compareTo(b);
    });
    final best = candidates.first;
    return best.length > 1024 ? best.substring(0, 1024) : best;
  }

  /// Record a live public message. Returns the clean text to auto-send if threshold is hit.
  String? record({
    required String podId,
    required String rawText,
    required String senderKey,
    double? nowSeconds,
  }) {
    if (!enabled) {
      lastStatus = <String, dynamic>{'state': 'disabled'};
      return null;
    }
    final clean = rawText.trim();
    if (clean.isEmpty) return null;
    final norm = normalizeChatText(clean);
    if (norm.isEmpty) return null;

    final ts = nowSeconds ?? (DateTime.now().millisecondsSinceEpoch / 1000.0);
    final rem = cooldownRemaining(nowSeconds: ts);
    if (rem > 0.0) {
      lastStatus = <String, dynamic>{
        'state': 'cooldown',
        'text': clean.length > 60 ? clean.substring(0, 60) : clean,
        'cooldown_remaining': rem.round(),
      };
      return null;
    }

    final bucket = '$podId|$norm';
    final cutoff = ts - windowSeconds;
    final existing = (_hits[bucket] ?? const <({double ts, String sender, String raw})>[])
        .where((e) => e.ts >= cutoff)
        .toList();
    final sKey = senderKey.trim().toLowerCase();
    existing.add((
      ts: ts,
      sender: sKey.isEmpty ? 'anon_${existing.length}' : sKey,
      raw: clean,
    ));
    _hits[bucket] = existing;

    final count = distinctUsers
        ? existing.map((e) => e.sender).toSet().length
        : existing.length;

    if (count >= threshold) {
      final reply = _pickBestReplyText(existing);
      _hits.clear();
      _lastSentAt = ts;
      lastStatus = <String, dynamic>{
        'state': 'sent',
        'text': reply.length > 60 ? reply.substring(0, 60) : reply,
        'count': count,
        'threshold': threshold,
        'cooldown_remaining': cooldownSeconds.round(),
      };
      return reply.isNotEmpty ? reply : (clean.length > 1024 ? clean.substring(0, 1024) : clean);
    }

    lastStatus = <String, dynamic>{
      'state': 'counting',
      'text': clean.length > 60 ? clean.substring(0, 60) : clean,
      'count': count,
      'threshold': threshold,
      'cooldown_remaining': 0,
    };
    return null;
  }
}
