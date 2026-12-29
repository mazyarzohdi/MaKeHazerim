import 'dart:convert';
import 'dart:io';

import 'package:html/parser.dart' as html_parser;

import '../../core/utils/persian_utils.dart';
import '../../domain/models/app_models.dart';
import '../../domain/services/schedule_evaluator.dart';
import 'http_cookie_client.dart';

const String vadamapBaseUrl = 'https://vadamap.ec.iau.ir';
const String vadamapDataPath = '/data/data.json';

class VadamapService {
  VadamapService({this.cacheFile});

  final File? cacheFile;
  Map<String, dynamic>? _cachedData;

  Future<Map<String, dynamic>> loadData({bool forceRefresh = false}) async {
    if (!forceRefresh && _cachedData != null) return _cachedData!;

    final cf = cacheFile;
    if (!forceRefresh && cf != null && await cf.exists()) {
      try {
        final stat = await cf.stat();
        final age = DateTime.now().difference(stat.modified);
        if (age.inDays < 3) {
          final parsed = jsonDecode(await cf.readAsString());
          if (parsed is Map<String, dynamic> && parsed['provinces'] != null) {
            _cachedData = parsed;
            return parsed;
          }
        }
      } catch (_) {}
    }

    final client = HttpCookieClient();
    try {
      final resp = await client.request(
        'GET',
        '$vadamapBaseUrl$vadamapDataPath',
        timeout: const Duration(seconds: 25),
      );
      if (resp.statusCode == 200) {
        final parsed = jsonDecode(resp.bodyText);
        if (parsed is Map<String, dynamic> && parsed['provinces'] != null) {
          _cachedData = parsed;
          if (cf != null) {
            try {
              await cf.parent.create(recursive: true);
              await cf.writeAsString(jsonEncode(parsed));
            } catch (_) {}
          }
          return parsed;
        }
      }
    } catch (_) {
      if (cf != null && await cf.exists()) {
        final parsed = jsonDecode(await cf.readAsString());
        if (parsed is Map<String, dynamic>) {
          _cachedData = parsed;
          return parsed;
        }
      }
      rethrow;
    }

    throw Exception('دریافت فهرست واحدهای وادامپ ناموفق بود.');
  }

  Future<List<VadamapUnit>> searchUnits(String query, {bool forceRefresh = false}) async {
    final data = await loadData(forceRefresh: forceRefresh);
    final qNorm = normalizeFa(query);
    if (qNorm.isEmpty) return const <VadamapUnit>[];
    final qStripped = qNorm.replaceFirst(RegExp(r'^(واحد|مرکز|دانشگاه)\s+'), '').trim();
    final qTokens = qNorm.split(' ').where((t) => t.isNotEmpty).toList();

    final scored = <({int score, VadamapUnit unit})>[];
    final provinces = (data['provinces'] as List?) ?? const [];
    for (final rawProv in provinces) {
      if (rawProv is! Map) continue;
      final pname = (rawProv['name'] ?? '').toString();
      final pid = (rawProv['id'] ?? '').toString();
      final pnameN = normalizeFa(pname);
      final units = (rawProv['units'] as List?) ?? const [];
      for (final rawUnit in units) {
        if (rawUnit is! Map) continue;
        final uname = (rawUnit['name'] ?? '').toString();
        final uid = (rawUnit['id'] ?? '').toString();
        final rawTerms = (rawUnit['terms'] as List?) ?? const [];
        if (rawTerms.isEmpty) continue;

        final unameN = normalizeFa(uname);
        final unameS = unameN.replaceFirst(RegExp(r'^(واحد|مرکز|دانشگاه)\s+'), '').trim();

        var score = 0;
        if (unameN == qNorm) {
          score = 100;
        } else if (qStripped.isNotEmpty && unameS == qStripped) {
          score = 95;
        } else if (unameN.startsWith(qNorm)) {
          score = 80;
        } else if (qStripped.isNotEmpty && unameS.startsWith(qStripped)) {
          score = 75;
        } else if (unameN.contains(qNorm)) {
          score = 60;
        } else if (qStripped.isNotEmpty && unameN.contains(qStripped)) {
          score = 55;
        } else if (qTokens.isNotEmpty &&
            qTokens.every((tok) => '$unameN $pnameN'.contains(tok))) {
          score = 40;
        }

        if (score > 0) {
          final terms = rawTerms
              .whereType<Map>()
              .map((t) => VadamapTerm.fromJson(Map<String, dynamic>.from(t)))
              .toList();
          scored.add((
            score: score * 100 - uname.length,
            unit: VadamapUnit(
              provinceId: pid,
              provinceName: pname,
              unitId: uid,
              unitName: uname,
              terms: terms,
            ),
          ));
        }
      }
    }

    scored.sort((a, b) => b.score.compareTo(a.score));
    return scored.take(25).map((e) => e.unit).toList();
  }

  static VadamapTerm? pickDefaultTerm(List<VadamapTerm> terms, {String prefer = 'نیمسال دوم'}) {
    if (terms.isEmpty) return null;
    final prefC = compactFa(prefer);
    for (final t in terms) {
      if (t.active && compactFa(t.title).contains(prefC)) return t;
    }
    for (final t in terms) {
      if (t.active) return t;
    }
    return terms.first;
  }
}

class VadanaClient {
  final HttpCookieClient http = HttpCookieClient();
  String baseUrl = '';
  bool loggedIn = false;
  String studentName = '';

  bool isLoginPage(String url, String body) {
    final lowU = url.toLowerCase();
    if (lowU.contains('/login/index.php') || lowU.contains('/local/vadanalogin/')) {
      return true;
    }
    if (RegExp(r'''name=["']logintoken["']''', caseSensitive: false).hasMatch(body) &&
        RegExp(r'''id=["']loginform["']''', caseSensitive: false).hasMatch(body)) {
      return true;
    }
    return false;
  }

  String _extractLoginError(String body) {
    final doc = html_parser.parse(body);
    for (final sel in const ['#loginerrormessage', '.alert-danger', '.loginerrors', '.error']) {
      final el = doc.querySelector(sel);
      if (el != null) {
        final txt = el.text.replaceAll(RegExp(r'\s+'), ' ').trim();
        if (txt.isNotEmpty) return txt;
      }
    }
    return 'شماره دانشجویی یا رمز عبور نادرست است.';
  }

  Future<({String studentName, List<CourseInfo> courses})> login(
    String termUrl,
    String username,
    String password,
  ) async {
    http.clearCookies();
    loggedIn = false;
    final cleanTerm = termUrl.trim().replaceFirst(RegExp(r'/+$'), '');
    baseUrl = cleanTerm;

    final r1 = await http.request('GET', cleanTerm, timeout: const Duration(seconds: 25));
    if (r1.statusCode >= 400) {
      throw Exception('دسترسی به صفحه ورود وادانا ناموفق بود (HTTP ${r1.statusCode})');
    }

    var action = '$cleanTerm/login/index.php';
    final mAct = RegExp(r'''<form[^>]*action=["']([^"']*login/index\.php[^"']*)["']''',
            caseSensitive: false)
        .firstMatch(r1.bodyText);
    if (mAct != null) {
      action = Uri.parse(r1.finalUrl).resolve(decodeHtmlEntities(mAct.group(1) ?? '')).toString();
    }

    var token = '';
    final mTok1 = RegExp(
            r'''name=["']logintoken["'][^>]*value=["']([^"']+)["']''',
            caseSensitive: false)
        .firstMatch(r1.bodyText);
    final mTok2 = RegExp(
            r'''value=["']([^"']+)["'][^>]*name=["']logintoken["']''',
            caseSensitive: false)
        .firstMatch(r1.bodyText);
    if (mTok1 != null) {
      token = decodeHtmlEntities(mTok1.group(1) ?? '');
    } else if (mTok2 != null) {
      token = decodeHtmlEntities(mTok2.group(1) ?? '');
    }

    final form = <String, String>{
      'username': username.trim(),
      'password': password,
      if (token.isNotEmpty) 'logintoken': token,
    };

    var dash = await http.request(
      'POST',
      action,
      formData: form,
      referer: r1.finalUrl,
      timeout: const Duration(seconds: 25),
    );
    if (dash.statusCode >= 400) {
      throw Exception('ارسال اطلاعات ورود ناموفق بود (HTTP ${dash.statusCode})');
    }
    if (isLoginPage(dash.finalUrl, dash.bodyText)) {
      throw Exception(_extractLoginError(dash.bodyText));
    }

    if (!Uri.parse(dash.finalUrl).path.contains('/my')) {
      dash = await http.request(
        'GET',
        '$cleanTerm/my/',
        referer: dash.finalUrl,
        timeout: const Duration(seconds: 25),
      );
      if (isLoginPage(dash.finalUrl, dash.bodyText)) {
        throw Exception('نشست کاربری وادانا تأیید نشد.');
      }
    }

    loggedIn = true;
    studentName = _parseStudentName(dash.bodyText);
    final courses = _parseCourses(dash.bodyText, dash.finalUrl);
    return (studentName: studentName, courses: courses);
  }

  Future<({String studentName, List<CourseInfo> courses})> refreshCourses() async {
    if (baseUrl.isEmpty) {
      throw Exception('ابتدا باید وارد سامانه وادانا شوید.');
    }
    final dash = await http.request('GET', '$baseUrl/my/', timeout: const Duration(seconds: 25));
    if (dash.statusCode >= 400) {
      throw Exception('خطا در دریافت میزکار (HTTP ${dash.statusCode})');
    }
    if (isLoginPage(dash.finalUrl, dash.bodyText)) {
      loggedIn = false;
      throw Exception('SESSION_EXPIRED');
    }
    final name = _parseStudentName(dash.bodyText);
    if (name.isNotEmpty) studentName = name;
    final courses = _parseCourses(dash.bodyText, dash.finalUrl);
    return (studentName: studentName, courses: courses);
  }

  String _parseStudentName(String dashHtml) {
    final m = RegExp(r'خوش\s*(?:اومدی|آمدید|آمدی)\s+([^!<\n👋]{1,40})').firstMatch(dashHtml);
    if (m != null) return decodeHtmlEntities(m.group(1) ?? '').trim();
    final doc = html_parser.parse(dashHtml);
    final el = doc.querySelector('.usertext') ?? doc.querySelector("[data-title*='profile']");
    if (el != null) {
      return el.text.replaceAll(RegExp(r'\s+'), ' ').trim();
    }
    return '';
  }

  List<CourseInfo> _parseCourses(String dashHtml, String pageUrl) {
    final doc = html_parser.parse(dashHtml);
    final baseUri = Uri.parse(pageUrl);
    final courses = <CourseInfo>[];
    final seenIds = <String>{};
    final courseHrefRe = RegExp(r'course/view\.php\?.*id=(\d+)', caseSensitive: false);

    for (final tr in doc.querySelectorAll('tr')) {
      final links = tr.querySelectorAll('a[href]');
      for (final a in links) {
        final rawHref = a.attributes['href'] ?? '';
        final m = courseHrefRe.firstMatch(rawHref);
        if (m == null) continue;
        final cid = m.group(1)!;
        if (!seenIds.add(cid)) break;
        final href = baseUri.resolve(rawHref).toString();
        final title = a.text.replaceAll(RegExp(r'\s+'), ' ').trim();
        final slots = <ClassSlot>[];
        final badges = tr.querySelectorAll('.custom-schedule-badge');
        if (badges.isNotEmpty) {
          for (final b in badges) {
            slots.addAll(parseScheduleText(b.text));
          }
        }
        if (slots.isEmpty) {
          slots.addAll(parseScheduleText(tr.text));
        }
        courses.add(CourseInfo(courseId: cid, title: title, url: href, slots: slots));
        break;
      }
    }

    if (courses.isEmpty) {
      for (final a in doc.querySelectorAll('a[href]')) {
        final rawHref = a.attributes['href'] ?? '';
        final m = courseHrefRe.firstMatch(rawHref);
        if (m == null) continue;
        final cid = m.group(1)!;
        if (!seenIds.add(cid)) continue;
        final title = a.text.replaceAll(RegExp(r'\s+'), ' ').trim();
        if (title.length < 2) continue;
        final href = baseUri.resolve(rawHref).toString();
        final parentText = a.parent?.text ?? '';
        courses.add(CourseInfo(
          courseId: cid,
          title: title,
          url: href,
          slots: parseScheduleText(parentText),
        ));
      }
    }
    return courses;
  }

  Future<List<String>> _extractJoinUrlsFromCoursePage(CourseInfo course) async {
    final resp = await http.request('GET', course.url, timeout: const Duration(seconds: 20));
    if (resp.statusCode >= 400) {
      throw Exception('خطا در باز کردن صفحه درس (HTTP ${resp.statusCode})');
    }
    if (isLoginPage(resp.finalUrl, resp.bodyText)) {
      loggedIn = false;
      throw Exception('SESSION_EXPIRED');
    }
    final doc = html_parser.parse(resp.bodyText);
    final baseUri = Uri.parse(resp.finalUrl);
    final urls = <String>[];
    void addUrl(String rawHref) {
      if (rawHref.trim().isEmpty) return;
      final full = baseUri.resolve(decodeHtmlEntities(rawHref)).toString();
      if (!urls.contains(full)) urls.add(full);
    }

    for (final a in doc.querySelectorAll('a[href]')) {
      final h = a.attributes['href'] ?? '';
      if (h.toLowerCase().contains('adobevc/join.php')) {
        addUrl(h);
      }
    }
    for (final a in doc.querySelectorAll('a[href]')) {
      final h = a.attributes['href'] ?? '';
      final hl = h.toLowerCase();
      if (hl.contains('adobeconnect') && (hl.contains('view.php') || hl.contains('join.php'))) {
        addUrl(h);
      }
    }
    final fallback = '$baseUrl/local/adobevc/join.php?courseid=${course.courseId}';
    if (!urls.contains(fallback)) urls.add(fallback);
    if (urls.isNotEmpty) course.joinUrl = urls.first;
    return urls;
  }

  Future<String> resolveJoinUrl(CourseInfo course, {bool forceRefresh = false}) async {
    if (course.joinUrl.isNotEmpty && !forceRefresh) return course.joinUrl;
    final urls = await _extractJoinUrlsFromCoursePage(course);
    return urls.first;
  }

  static bool isAdobeSessionUrl(String url) {
    final low = url.toLowerCase();
    if (!low.contains('session=')) return false;
    if (low.contains('/login/') || low.contains('/local/vadanalogin/')) return false;
    return low.startsWith('http://') || low.startsWith('https://');
  }

  Future<({String? url, String status})> _followJoinEndpoint(
    String joinUrl,
    String referer,
  ) async {
    var curUrl = joinUrl;
    var ref = referer;
    for (var i = 0; i < 8; i++) {
      final resp = await http.request(
        'GET',
        curUrl,
        referer: ref,
        followRedirects: false,
        timeout: const Duration(seconds: 20),
      );
      final loc = resp.headers['location'] ?? '';
      if (const {301, 302, 303, 307, 308}.contains(resp.statusCode) && loc.isNotEmpty) {
        final absLoc = Uri.parse(curUrl).resolve(loc).toString();
        final lowLoc = absLoc.toLowerCase();
        if (isAdobeSessionUrl(absLoc)) {
          return (url: absLoc, status: 'ok');
        }
        if (lowLoc.contains('/login/') || lowLoc.contains('/local/vadanalogin/')) {
          loggedIn = false;
          return (url: null, status: 'session_expired');
        }
        if (lowLoc.contains('course/view.php') ||
            lowLoc.replaceFirst(RegExp(r'/+$'), '') == baseUrl.replaceFirst(RegExp(r'/+$'), '')) {
          return (url: null, status: 'not_open');
        }
        ref = curUrl;
        curUrl = absLoc;
        continue;
      }

      if (isLoginPage(curUrl, resp.bodyText)) {
        loggedIn = false;
        return (url: null, status: 'session_expired');
      }
      final mAc = RegExp(r'''https?://[^\s"'<>]+\?[^\s"'<>]*session=[^\s"'<>]+''',
              caseSensitive: false)
          .firstMatch(resp.bodyText);
      if (mAc != null) {
        final cand = decodeHtmlEntities(mAc.group(0)!);
        if (isAdobeSessionUrl(cand)) return (url: cand, status: 'ok');
      }
      final mMeta = RegExp(
        r'''<meta[^>]+http-equiv=["']?refresh["']?[^>]+content=["'][^"']*url=([^"'>;\s]+)''',
        caseSensitive: false,
      ).firstMatch(resp.bodyText);
      if (mMeta != null) {
        final nxt = Uri.parse(curUrl).resolve(decodeHtmlEntities(mMeta.group(1)!)).toString();
        if (isAdobeSessionUrl(nxt)) return (url: nxt, status: 'ok');
        if (nxt != curUrl) {
          ref = curUrl;
          curUrl = nxt;
          continue;
        }
      }
      if (curUrl.toLowerCase().contains('adobeconnect') &&
          curUrl.toLowerCase().contains('view.php')) {
        final mBtn = RegExp(
          r'''href=["']([^"']*(?:adobeconnect/join\.php|adobevc/join\.php|launch\.php)[^"']*)["']''',
          caseSensitive: false,
        ).firstMatch(resp.bodyText);
        if (mBtn != null) {
          final nxt = Uri.parse(curUrl).resolve(decodeHtmlEntities(mBtn.group(1)!)).toString();
          if (nxt != curUrl) {
            ref = curUrl;
            curUrl = nxt;
            continue;
          }
        }
      }
      return (url: null, status: 'not_open');
    }
    return (url: null, status: 'not_open');
  }

  /// Returns (url, status) where status is 'ok', 'not_open', or 'session_expired'.
  Future<({String? url, String status})> tryGetAdobeConnectUrl(CourseInfo course) async {
    final tried = <String>[];
    if (course.joinUrl.isNotEmpty) {
      final firstRes = await _followJoinEndpoint(course.joinUrl, course.url);
      if (firstRes.status == 'ok' || firstRes.status == 'session_expired') {
        return firstRes;
      }
      tried.add(course.joinUrl);
    }

    List<String> candidates;
    try {
      candidates = await _extractJoinUrlsFromCoursePage(course);
    } catch (e) {
      if (e.toString().contains('SESSION_EXPIRED')) {
        return (url: null, status: 'session_expired');
      }
      rethrow;
    }

    for (final cand in candidates) {
      if (tried.contains(cand)) continue;
      final res = await _followJoinEndpoint(cand, course.url);
      if (res.status == 'ok' && res.url != null) {
        course.joinUrl = cand;
        return res;
      }
      if (res.status == 'session_expired') return res;
    }
    return (url: null, status: 'not_open');
  }
}
