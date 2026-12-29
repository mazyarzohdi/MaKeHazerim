import 'dart:async';
import 'dart:convert';
import 'dart:io';

class HttpSessionResponse {
  const HttpSessionResponse({
    required this.statusCode,
    required this.finalUrl,
    required this.headers,
    required this.bodyBytes,
    required this.bodyText,
  });

  final int statusCode;
  final String finalUrl;
  final Map<String, String> headers;
  final List<int> bodyBytes;
  final String bodyText;
}

/// Lightweight cookie-aware HTTP/HTTPS session built on pure dart:io HttpClient.
/// Supports manual 302 redirect inspection (for Vadana -> Adobe Connect & Quiz SSO),
/// gzip/deflate decoding, retries, HTTP Date header capture for Iran time sync,
/// and transparent Android VPN-bypass loopback proxy routing for university traffic.
class HttpCookieClient {
  HttpCookieClient({String? proxyUrl, this.useDirectBypass = true})
      : _proxyUrl = proxyUrl ?? '';

  /// Global hook registered by AppController returning `127.0.0.1:<port>` when
  /// VPN is active and Android DirectBypassProxy is enabled & ready.
  static Future<String?> Function()? directProxyResolver;

  static const String userAgent =
      'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36';

  final String _proxyUrl;
  final bool useDirectBypass;
  final Map<String, Map<String, String>> _cookies = <String, Map<String, String>>{};
  DateTime? lastServerUtc;

  static Future<HttpClient> buildBypassHttpClient({
    required bool useDirectBypass,
    Duration timeout = const Duration(seconds: 15),
  }) async {
    final client = HttpClient();
    client.connectionTimeout = timeout;
    client.autoUncompress = true;
    client.userAgent = userAgent;
    if (useDirectBypass && directProxyResolver != null) {
      try {
        final directAddr = await directProxyResolver!();
        if (directAddr != null && directAddr.isNotEmpty) {
          client.findProxy = (_) => 'PROXY $directAddr';
        }
      } catch (_) {}
    }
    return client;
  }

  void clearCookies() => _cookies.clear();

  String _cookieHeaderFor(String host) {
    final hostL = host.toLowerCase();
    final pairs = <String>[];
    for (final entry in _cookies.entries) {
      final dom = entry.key;
      if (hostL == dom || hostL.endsWith('.$dom')) {
        for (final kv in entry.value.entries) {
          pairs.add('${kv.key}=${kv.value}');
        }
      }
    }
    return pairs.join('; ');
  }

  void _storeCookies(String host, List<Cookie> responseCookies, List<String>? rawSetCookies) {
    final hostL = host.toLowerCase();
    for (final c in responseCookies) {
      final dom = (c.domain ?? hostL).replaceFirst(RegExp(r'^\.+'), '').toLowerCase();
      if (c.value.toLowerCase() == 'deleted' || (c.maxAge != null && c.maxAge == 0)) {
        _cookies[dom]?.remove(c.name);
      } else {
        (_cookies[dom] ??= <String, String>{})[c.name] = c.value;
      }
    }
    if (responseCookies.isEmpty && rawSetCookies != null) {
      for (final raw in rawSetCookies) {
        final part = raw.split(';').first;
        final idx = part.indexOf('=');
        if (idx <= 0) continue;
        final name = part.substring(0, idx).trim();
        final val = part.substring(idx + 1).trim();
        if (val.toLowerCase() == 'deleted') {
          _cookies[hostL]?.remove(name);
        } else {
          (_cookies[hostL] ??= <String, String>{})[name] = val;
        }
      }
    }
  }

  HttpClient _buildClient(Duration timeout, {String? overrideProxy}) {
    final client = HttpClient();
    client.connectionTimeout = timeout;
    client.autoUncompress = true;
    client.userAgent = userAgent;
    final activeProxy = (overrideProxy != null && overrideProxy.trim().isNotEmpty)
        ? overrideProxy.trim()
        : _proxyUrl.trim();
    if (activeProxy.isNotEmpty) {
      final p = activeProxy
          .replaceFirst(RegExp(r'^https?://', caseSensitive: false), '')
          .replaceFirst(RegExp(r'^socks5h?://', caseSensitive: false), '');
      client.findProxy = (_) => 'PROXY $p';
    }
    return client;
  }

  Future<HttpSessionResponse> request(
    String method,
    String url, {
    Map<String, String>? formData,
    Object? jsonBody,
    Map<String, String>? extraHeaders,
    String? referer,
    bool followRedirects = true,
    int maxRedirects = 10,
    Duration timeout = const Duration(seconds: 22),
    int retries = 2,
  }) async {
    var curMethod = method.toUpperCase();
    var curUrl = url;
    var curForm = formData;
    var curJson = jsonBody;
    var curRef = referer;

    for (var hop = 0; hop <= maxRedirects; hop++) {
      HttpSessionResponse? resp;
      Object? lastErr;
      for (var attempt = 0; attempt <= retries; attempt++) {
        try {
          resp = await _requestOnce(
            curMethod,
            curUrl,
            formData: curForm,
            jsonBody: curJson,
            extraHeaders: extraHeaders,
            referer: curRef,
            timeout: timeout,
          );
          lastErr = null;
          break;
        } catch (e) {
          lastErr = e;
          if (attempt < retries) {
            await Future<void>.delayed(const Duration(milliseconds: 450));
          }
        }
      }
      if (lastErr != null || resp == null) {
        throw lastErr ?? Exception('خطا در اتصال به $curUrl');
      }

      final loc = resp.headers['location'] ?? '';
      if (followRedirects &&
          const {301, 302, 303, 307, 308}.contains(resp.statusCode) &&
          loc.isNotEmpty) {
        curRef = curUrl;
        curUrl = Uri.parse(curUrl).resolve(loc).toString();
        if (const {301, 302, 303}.contains(resp.statusCode)) {
          curMethod = 'GET';
          curForm = null;
          curJson = null;
        }
        continue;
      }
      return resp;
    }
    throw Exception('تعداد ریدایرکت‌ها از حد مجاز بیشتر شد: $url');
  }

  Future<HttpSessionResponse> _requestOnce(
    String method,
    String url, {
    Map<String, String>? formData,
    Object? jsonBody,
    Map<String, String>? extraHeaders,
    String? referer,
    required Duration timeout,
  }) async {
    String? directProxy;
    if (useDirectBypass && _proxyUrl.trim().isEmpty && directProxyResolver != null) {
      try {
        directProxy = await directProxyResolver!();
      } catch (_) {
        directProxy = null;
      }
    }

    if (directProxy != null && directProxy.isNotEmpty) {
      try {
        return await _executeHttp(
          method,
          url,
          formData: formData,
          jsonBody: jsonBody,
          extraHeaders: extraHeaders,
          referer: referer,
          timeout: timeout,
          overrideProxy: directProxy,
        );
      } catch (_) {
        // Fallback once to default OS route (e.g. if user's VPN enforces lockdown
        // but already has geosite:ir -> Direct split-tunnel rule).
      }
    }
    return _executeHttp(
      method,
      url,
      formData: formData,
      jsonBody: jsonBody,
      extraHeaders: extraHeaders,
      referer: referer,
      timeout: timeout,
    );
  }

  Future<HttpSessionResponse> _executeHttp(
    String method,
    String url, {
    Map<String, String>? formData,
    Object? jsonBody,
    Map<String, String>? extraHeaders,
    String? referer,
    required Duration timeout,
    String? overrideProxy,
  }) async {
    final uri = Uri.parse(url);
    final client = _buildClient(timeout, overrideProxy: overrideProxy);
    try {
      final req = await client.openUrl(method, uri).timeout(timeout);
      req.followRedirects = false;
      req.headers.set(HttpHeaders.userAgentHeader, userAgent);
      req.headers.set(
        HttpHeaders.acceptHeader,
        jsonBody != null
            ? 'application/json'
            : 'text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7',
      );
      req.headers.set(HttpHeaders.acceptLanguageHeader, 'fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7');
      final ck = _cookieHeaderFor(uri.host);
      if (ck.isNotEmpty) {
        req.headers.set(HttpHeaders.cookieHeader, ck);
      }
      if (referer != null && referer.isNotEmpty) {
        req.headers.set(HttpHeaders.refererHeader, referer);
      }
      extraHeaders?.forEach((k, v) {
        if (v.isNotEmpty) req.headers.set(k, v);
      });

      if (method == 'POST' || method == 'PUT' || method == 'PATCH') {
        if (jsonBody != null) {
          final bytes = utf8.encode(jsonEncode(jsonBody));
          req.headers.contentType = ContentType.json;
          req.contentLength = bytes.length;
          req.add(bytes);
        } else if (formData != null) {
          final encoded = formData.entries
              .map((e) =>
                  '${Uri.encodeQueryComponent(e.key)}=${Uri.encodeQueryComponent(e.value)}')
              .join('&');
          final bytes = utf8.encode(encoded);
          req.headers.set(HttpHeaders.contentTypeHeader, 'application/x-www-form-urlencoded');
          req.contentLength = bytes.length;
          req.add(bytes);
        }
      }

      final resp = await req.close().timeout(timeout);
      final bytes = <int>[];
      await for (final chunk in resp.timeout(timeout)) {
        bytes.addAll(chunk);
      }

      final hdrMap = <String, String>{};
      resp.headers.forEach((name, values) {
        if (values.isNotEmpty) {
          hdrMap[name.toLowerCase()] = values.join(', ');
        }
      });

      _storeCookies(uri.host, resp.cookies, resp.headers[HttpHeaders.setCookieHeader]);

      final dateHdr = hdrMap['date'];
      if (dateHdr != null && dateHdr.isNotEmpty) {
        try {
          lastServerUtc = HttpDate.parse(dateHdr).toUtc();
        } catch (_) {}
      }

      final text = utf8.decode(bytes, allowMalformed: true);
      return HttpSessionResponse(
        statusCode: resp.statusCode,
        finalUrl: url,
        headers: hdrMap,
        bodyBytes: bytes,
        bodyText: text,
      );
    } finally {
      client.close(force: true);
    }
  }

  Future<({int statusCode, dynamic json, String rawText})> requestJson(
    String method,
    String url, {
    Object? jsonBody,
    Map<String, String>? headers,
    Duration timeout = const Duration(seconds: 22),
    int retries = 2,
  }) async {
    final resp = await request(
      method,
      url,
      jsonBody: jsonBody,
      extraHeaders: headers,
      followRedirects: true,
      timeout: timeout,
      retries: retries,
    );
    dynamic parsed;
    if (resp.bodyText.trim().isNotEmpty) {
      try {
        parsed = jsonDecode(resp.bodyText);
      } catch (_) {}
    }
    return (statusCode: resp.statusCode, json: parsed, rawText: resp.bodyText);
  }
}
