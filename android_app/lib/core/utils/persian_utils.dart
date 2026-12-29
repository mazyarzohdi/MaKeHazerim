import 'dart:convert';

const String appNameFa = 'ما که حاضریم';
const String appVersion = '0.1.3';

const List<String> weekdayNamesFa = <String>[
  'شنبه',
  'یکشنبه',
  'دوشنبه',
  'سه‌شنبه',
  'چهارشنبه',
  'پنجشنبه',
  'جمعه',
];

const List<String> jalaliMonthsFa = <String>[
  'فروردین',
  'اردیبهشت',
  'خرداد',
  'تیر',
  'مرداد',
  'شهریور',
  'مهر',
  'آبان',
  'آذر',
  'دی',
  'بهمن',
  'اسفند',
];

const Map<String, String> _persianDigitMap = <String, String>{
  '0': '۰',
  '1': '۱',
  '2': '۲',
  '3': '۳',
  '4': '۴',
  '5': '۵',
  '6': '۶',
  '7': '۷',
  '8': '۸',
  '9': '۹',
};

const Map<String, String> _asciiDigitMap = <String, String>{
  '۰': '0', '۱': '1', '۲': '2', '۳': '3', '۴': '4',
  '۵': '5', '۶': '6', '۷': '7', '۸': '8', '۹': '9',
  '٠': '0', '١': '1', '٢': '2', '٣': '3', '٤': '4',
  '٥': '5', '٦': '6', '٧': '7', '٨': '8', '٩': '9',
};

const Map<String, String> _faNormMap = <String, String>{
  'ي': 'ی',
  'ى': 'ی',
  'ئ': 'ی',
  'ك': 'ک',
  'ة': 'ه',
  'أ': 'ا',
  'إ': 'ا',
  'آ': 'ا',
  '\u200c': ' ',
  '\u200b': '',
  '\ufeff': '',
};

const Map<String, String> _chatNormMap = <String, String>{
  'ي': 'ی',
  'ى': 'ی',
  'ئ': 'ی',
  'ك': 'ک',
  'ة': 'ه',
  'أ': 'ا',
  'إ': 'ا',
  'آ': 'ا',
  '\u200c': ' ',
  '\u200b': '',
  '\ufeff': '',
};

final RegExp _arabicDiacriticsRe = RegExp(r'[\u064B-\u065F\u0670\u0640]');
final RegExp _edgePunctRe = RegExp(
  r'''^[\s!.,،؛;:?؟…\-_*~"'`()\[\]{}«»]+|[\s!.,،؛;:?؟…\-_*~"'`()\[\]{}«»]+$''',
);
final RegExp _stretchAnyRe = RegExp(r'(.)\1{2,}');
final RegExp _persianEndStretchRe = RegExp(r'([\u0621-\u06FF])\1+(?=\s|$)');

final RegExp _persianCharRe = RegExp(r'[\u0600-\u06FF]');
final RegExp _latinCharRe = RegExp(r'[A-Za-z]');
final RegExp _multiSpaceRe = RegExp(r'\s+');
final RegExp _imgTagRe = RegExp(r'<img\b[^>]*>', caseSensitive: false);

String toPersianDigits(Object value) {
  final raw = value.toString();
  final sb = StringBuffer();
  for (var i = 0; i < raw.length; i++) {
    final ch = raw[i];
    sb.write(_persianDigitMap[ch] ?? ch);
  }
  return sb.toString();
}

String toAsciiDigits(String text) {
  final sb = StringBuffer();
  for (var i = 0; i < text.length; i++) {
    final ch = text[i];
    sb.write(_asciiDigitMap[ch] ?? ch);
  }
  return sb.toString();
}

String normalizeFa(String text) {
  final ascii = toAsciiDigits(text);
  final sb = StringBuffer();
  for (var i = 0; i < ascii.length; i++) {
    final ch = ascii[i];
    sb.write(_faNormMap[ch] ?? ch);
  }
  return sb.toString().toLowerCase().replaceAll(_multiSpaceRe, ' ').trim();
}

String compactFa(String text) => normalizeFa(text).replaceAll(' ', '');

String normalizeChatText(String text) {
  final ascii = toAsciiDigits(text);
  final sb = StringBuffer();
  for (var i = 0; i < ascii.length; i++) {
    final ch = ascii[i];
    sb.write(_chatNormMap[ch] ?? ch);
  }
  var cleaned = sb.toString().replaceAll(_arabicDiacriticsRe, '');
  // Full English case-insensitivity (Present == present == PRESENT)
  cleaned = cleaned.toLowerCase().replaceAll(_multiSpaceRe, ' ').trim();
  cleaned = cleaned.replaceAll(_edgePunctRe, '').trim();
  cleaned = cleaned.replaceAllMapped(_stretchAnyRe, (m) => m.group(1) ?? '');
  cleaned = cleaned.replaceAllMapped(_persianEndStretchRe, (m) => m.group(1) ?? '');
  return cleaned.replaceAll(_multiSpaceRe, ' ').trim();
}

String stripImgTags(String text) => text.replaceAll(_imgTagRe, '').trim();

bool isMostlyLtr(String text) {
  final fa = _persianCharRe.allMatches(text).length;
  final en = _latinCharRe.allMatches(text).length;
  return en > fa * 1.2;
}

/// Convert Dart DateTime.weekday (Mon=1..Sun=7) to Iran weekday (Sat=0..Fri=6).
int dartWeekdayToIran(int dartWeekday) => (dartWeekday + 1) % 7;

/// Convert UTC DateTime to Iran Standard Time (UTC+03:30, no DST since 2023).
DateTime toIranTime(DateTime dt) =>
    dt.toUtc().add(const Duration(hours: 3, minutes: 30));

/// Standard Kazimierz M. Borkowski / Jalaali calendar conversion.
({int year, int month, int day}) gregorianToJalali(int gy, int gm, int gd) {
  const gdm = <int>[0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  final gy2 = gm > 2 ? gy + 1 : gy;
  var days = 355666 +
      (365 * gy) +
      ((gy2 + 3) ~/ 4) -
      ((gy2 + 99) ~/ 100) +
      ((gy2 + 399) ~/ 400) +
      gd +
      gdm[gm - 1];
  var jy = -1595 + (33 * (days ~/ 12053));
  days %= 12053;
  jy += 4 * (days ~/ 1461);
  days %= 1461;
  if (days > 365) {
    jy += (days - 1) ~/ 365;
    days = (days - 1) % 365;
  }
  final int jm;
  final int jd;
  if (days < 186) {
    jm = 1 + (days ~/ 31);
    jd = 1 + (days % 31);
  } else {
    jm = 7 + ((days - 186) ~/ 30);
    jd = 1 + ((days - 186) % 30);
  }
  return (year: jy, month: jm, day: jd);
}

String formatJalaliFull(DateTime iranDt) {
  final j = gregorianToJalali(iranDt.year, iranDt.month, iranDt.day);
  final wname = weekdayNamesFa[dartWeekdayToIran(iranDt.weekday)];
  final mname = jalaliMonthsFa[j.month - 1];
  return '$wname، ${toPersianDigits(j.day)} $mname ${toPersianDigits(j.year)}';
}

String formatJalaliNumeric(DateTime iranDt) {
  final j = gregorianToJalali(iranDt.year, iranDt.month, iranDt.day);
  final y = j.year.toString().padLeft(4, '0');
  final m = j.month.toString().padLeft(2, '0');
  final d = j.day.toString().padLeft(2, '0');
  return '$y/$m/$d';
}

String formatTimeHms(DateTime dt) {
  final h = dt.hour.toString().padLeft(2, '0');
  final m = dt.minute.toString().padLeft(2, '0');
  final s = dt.second.toString().padLeft(2, '0');
  return '$h:$m:$s';
}

String formatCountdown(num seconds) {
  final total = seconds < 0 ? 0 : seconds.round();
  final h = total ~/ 3600;
  final rem = total % 3600;
  final m = rem ~/ 60;
  final s = rem % 60;
  return '${h.toString().padLeft(2, '0')}:'
      '${m.toString().padLeft(2, '0')}:'
      '${s.toString().padLeft(2, '0')}';
}

String formatDurationFa(num seconds) {
  final total = seconds < 0 ? 0 : seconds.round();
  final h = total ~/ 3600;
  final rem = total % 3600;
  final m = rem ~/ 60;
  final s = rem % 60;
  if (h > 0) {
    return '${toPersianDigits(h)} ساعت و ${toPersianDigits(m)} دقیقه';
  }
  if (m > 0) {
    return '${toPersianDigits(m)} دقیقه و ${toPersianDigits(s)} ثانیه';
  }
  return '${toPersianDigits(s)} ثانیه';
}

String makeSessionHash(String host, String path, String session) {
  final raw = utf8.encode(
    '${host.trim().toLowerCase()}|${path.trim().toLowerCase()}|${session.trim()}',
  );
  // Deterministic 64-bit FNV-1a hex fingerprint (non-reversible session identifier)
  var h1 = BigInt.parse('14695981039346656037');
  var h2 = BigInt.parse('1099511628211');
  final mask = (BigInt.one << 64) - BigInt.one;
  for (final b in raw) {
    h1 = ((h1 ^ BigInt.from(b)) * h2) & mask;
  }
  return h1.toRadixString(16).padLeft(16, '0');
}

String decodeHtmlEntities(String input) {
  if (!input.contains('&')) return input;
  return input
      .replaceAll('&nbsp;', ' ')
      .replaceAll('&amp;', '&')
      .replaceAll('&lt;', '<')
      .replaceAll('&gt;', '>')
      .replaceAll('&quot;', '"')
      .replaceAll('&#39;', "'")
      .replaceAll('&apos;', "'")
      .replaceAll('&zwnj;', '\u200c')
      .replaceAllMapped(RegExp(r'&#(\d+);'), (m) {
        final code = int.tryParse(m.group(1) ?? '');
        return code != null ? String.fromCharCode(code) : m.group(0)!;
      })
      .replaceAllMapped(RegExp(r'&#x([0-9a-fA-F]+);'), (m) {
        final code = int.tryParse(m.group(1) ?? '', radix: 16);
        return code != null ? String.fromCharCode(code) : m.group(0)!;
      });
}
