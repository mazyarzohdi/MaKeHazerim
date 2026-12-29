package ir.makehazerim.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URL
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Local loopback HTTP/CONNECT proxy (127.0.0.1:<ephemeral>) that binds outbound
 * TCP sockets and DNS lookups directly to Android's underlying physical non-VPN
 * network (Wi-Fi / Cellular with NET_CAPABILITY_NOT_VPN).
 *
 * Allows Iranian university portals (Vadana, Vadamap, Adobe Connect WSS/HTTPS, Quiz)
 * to connect directly even while the user has a VPN active — while keeping Gemini Live
 * on the VPN tunnel.
 */
class DirectBypassProxy(private val context: Context) {
    private val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    private val physicalNetworks = ConcurrentHashMap<Network, NetworkCapabilities>()
    private val running = AtomicBoolean(false)
    private val acceptExecutor = Executors.newSingleThreadExecutor()
    private val ioExecutor = Executors.newCachedThreadPool()

    @Volatile
    private var serverSocket: ServerSocket? = null

    @Volatile
    var port: Int = 0
        private set

    private var networkCallback: ConnectivityManager.NetworkCallback? = null

    companion object {
        private val ALLOWED_PORTS = setOf(80, 443, 1935, 8080, 8443, 8506)
    }

    fun start() {
        if (!running.compareAndSet(false, true)) return
        registerPhysicalNetworkTracker()
        startLoopbackProxy()
    }

    fun dispose() {
        if (!running.compareAndSet(true, false)) return
        try {
            networkCallback?.let { cm.unregisterNetworkCallback(it) }
        } catch (_: Throwable) {
        }
        networkCallback = null
        physicalNetworks.clear()
        try {
            serverSocket?.close()
        } catch (_: Throwable) {
        }
        serverSocket = null
        port = 0
        acceptExecutor.shutdownNow()
        ioExecutor.shutdownNow()
    }

    private fun registerPhysicalNetworkTracker() {
        try {
            val req = NetworkRequest.Builder()
                .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                .addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
                .build()
            val cb = object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    lastBindBlockedByVpn = false
                    cm.getNetworkCapabilities(network)?.let { caps ->
                        if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                            physicalNetworks[network] = caps
                        }
                    }
                }

                override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                    if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                        physicalNetworks[network] = caps
                    } else {
                        physicalNetworks.remove(network)
                    }
                }

                override fun onLost(network: Network) {
                    lastBindBlockedByVpn = false
                    physicalNetworks.remove(network)
                }
            }
            networkCallback = cb
            cm.registerNetworkCallback(req, cb)
        } catch (_: Throwable) {
        }
    }

    fun pickPhysicalNetwork(): Pair<Network, String>? {
        val candidates = mutableListOf<Triple<Int, Network, String>>()

        fun consider(net: Network, caps: NetworkCapabilities?) {
            if (caps == null) return
            if (caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) return
            if (!caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)) return
            val (prio, name) = when {
                caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> 1 to "Wi-Fi"
                caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> 2 to "اترنت"
                caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> 3 to "اینترنت همراه"
                else -> 4 to "شبکه مستقیم"
            }
            candidates.add(Triple(prio, net, name))
        }

        for ((net, caps) in physicalNetworks) {
            consider(net, caps)
        }
        if (candidates.isEmpty()) {
            try {
                @Suppress("DEPRECATION")
                for (net in cm.allNetworks) {
                    consider(net, cm.getNetworkCapabilities(net))
                }
            } catch (_: Throwable) {
            }
        }
        candidates.sortBy { it.first }
        return candidates.firstOrNull()?.let { it.second to it.third }
    }

    private fun startLoopbackProxy() {
        try {
            val ss = ServerSocket(0, 48, InetAddress.getByName("127.0.0.1"))
            serverSocket = ss
            port = ss.localPort
            acceptExecutor.execute {
                while (running.get() && !ss.isClosed) {
                    try {
                        val client = ss.accept()
                        ioExecutor.execute { handleClient(client) }
                    } catch (_: Throwable) {
                        if (!running.get()) break
                    }
                }
            }
        } catch (_: Throwable) {
            port = 0
        }
    }

    fun getConfig(): Map<String, Any> {
        val picked = pickPhysicalNetwork()
        val vpnActive = isVpnActive()
        return mapOf(
            "ready" to (port > 0 && picked != null),
            "port" to port,
            "host" to "127.0.0.1",
            "hasPhysicalNetwork" to (picked != null),
            "physicalTransport" to (picked?.second ?: ""),
            "vpnActive" to vpnActive
        )
    }

    @Volatile
    private var lastBindBlockedByVpn: Boolean = false

    fun probeBypass(targetHost: String = "vadamap.ec.iau.ir", targetPort: Int = 443): Map<String, Any> {
        val vpnActive = isVpnActive()
        val picked = pickPhysicalNetwork()
        if (picked == null) {
            return mapOf(
                "ok" to false,
                "vpnActive" to vpnActive,
                "bypassVerified" to false,
                "transport" to "",
                "port" to port,
                "detail" to "شبکه فیزیکی غیر-VPN (وای‌فای یا همراه) شناسایی نشد."
            )
        }
        val (net, transport) = picked
        val t0 = System.currentTimeMillis()
        var conn: HttpURLConnection? = null
        try {
            // Verify real DNS + end-to-end HTTPS response over the physical non-VPN network
            resolveDirectAddress(net, targetHost)
                ?: throw IllegalStateException("خطا در حل نام دامنه از شبکه فیزیکی")
            val scheme = if (targetPort == 80) "http" else "https"
            val url = URL("$scheme://$targetHost/")
            conn = (net.openConnection(url) as HttpURLConnection).apply {
                requestMethod = "HEAD"
                connectTimeout = 5000
                readTimeout = 5000
                instanceFollowRedirects = false
                setRequestProperty("User-Agent", "Mozilla/5.0")
            }
            val code = conn.responseCode
            val ms = (System.currentTimeMillis() - t0).coerceAtLeast(1)
            if (code in 200..399) {
                lastBindBlockedByVpn = false
                return mapOf(
                    "ok" to true,
                    "vpnActive" to vpnActive,
                    "bypassVerified" to true,
                    "transport" to transport,
                    "port" to port,
                    "latencyMs" to ms,
                    "detail" to if (vpnActive) {
                        "بایپس مستقیم VPN فعال است — پاسخ واقعی سرور از $transport (${ms}ms)"
                    } else {
                        "اتصال مستقیم به سرور دانشگاه از $transport برقرار است (${ms}ms)"
                    }
                )
            }
            throw IllegalStateException("پاسخ HTTP $code از سرور دانشگاه")
        } catch (e: Throwable) {
            try {
                conn?.disconnect()
            } catch (_: Throwable) {
            }
            conn = null
            val msg = (e.message ?: "").lowercase()
            val isEperm = e is SecurityException ||
                msg.contains("eperm") ||
                msg.contains("operation not permitted")
            if (vpnActive && isEperm) {
                lastBindBlockedByVpn = true
                // End-to-end HTTPS probe through current route (avoids local TUN TCP SYN-ACK false positives)
                val t1 = System.currentTimeMillis()
                var fbConn: HttpURLConnection? = null
                return try {
                    val scheme = if (targetPort == 80) "http" else "https"
                    fbConn = (URL("$scheme://$targetHost/").openConnection() as HttpURLConnection).apply {
                        requestMethod = "HEAD"
                        connectTimeout = 6000
                        readTimeout = 6000
                        instanceFollowRedirects = false
                        setRequestProperty("User-Agent", "Mozilla/5.0")
                    }
                    val code2 = fbConn.responseCode
                    val ms2 = (System.currentTimeMillis() - t1).coerceAtLeast(1)
                    if (code2 in 200..399) {
                        mapOf(
                            "ok" to true,
                            "vpnActive" to true,
                            "bypassVerified" to false,
                            "transport" to transport,
                            "port" to port,
                            "latencyMs" to ms2,
                            "detail" to "سرور دانشگاه پاسخ داد (HTTP $code2 در ${ms2}ms) — دسترسی کلاس از مسیر فعلی برقرار است."
                        )
                    } else {
                        mapOf(
                            "ok" to false,
                            "vpnActive" to true,
                            "bypassVerified" to false,
                            "transport" to transport,
                            "port" to port,
                            "detail" to "سرور دانشگاه اتصال از طریق VPN را رد کرد (HTTP $code2) و این VPN اجازه بایپس سیستمی نمی‌دهد.\nراه‌حل دائمی: در تنظیمات برنامه VPN وارد «تفکیک برنامه / Split Tunneling» شوید و «ما که حاضریم» را مستثنا کنید."
                        )
                    }
                } catch (_: Throwable) {
                    mapOf(
                        "ok" to false,
                        "vpnActive" to true,
                        "bypassVerified" to false,
                        "transport" to transport,
                        "port" to port,
                        "detail" to "این اپلیکیشن VPN اجازه عبور مستقیم خودکار به اندروید نمی‌دهد و سرور دانشگاه از طریق VPN پاسخ نداد.\nراه‌حل دائمی: در تنظیمات برنامه VPN وارد «تفکیک برنامه / Split Tunneling» شوید و «ما که حاضریم» را مستثنا کنید."
                    )
                } finally {
                    try {
                        fbConn?.disconnect()
                    } catch (_: Throwable) {
                    }
                }
            }
            return mapOf(
                "ok" to false,
                "vpnActive" to vpnActive,
                "bypassVerified" to false,
                "transport" to transport,
                "port" to port,
                "detail" to if (vpnActive) {
                    "خطای عبور مستقیم از VPN ($transport): اتصال به سرور دانشگاه برقرار نشد."
                } else {
                    "خطای اتصال مستقیم ($transport): ${e.message ?: "unknown"}"
                }
            )
        } finally {
            try {
                conn?.disconnect()
            } catch (_: Throwable) {
            }
        }
    }

    private fun isVpnActive(): Boolean {
        return try {
            val active = cm.activeNetwork
            val activeCaps = if (active != null) cm.getNetworkCapabilities(active) else null
            if (activeCaps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true) return true
            @Suppress("DEPRECATION")
            cm.allNetworks.any { n ->
                cm.getNetworkCapabilities(n)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true
            }
        } catch (_: Throwable) {
            false
        }
    }

    private fun resolveDirectAddress(net: Network, host: String): InetAddress? {
        val addrs = net.getAllByName(host)
        if (addrs.isEmpty()) return null
        val ipv4 = addrs.firstOrNull {
            it is Inet4Address && !isBogusAddress(it)
        }
        return ipv4 ?: addrs.firstOrNull { !isBogusAddress(it) } ?: addrs.first()
    }

    private fun isBogusAddress(addr: InetAddress): Boolean {
        if (addr.isLoopbackAddress || addr.isAnyLocalAddress || addr.isLinkLocalAddress) return true
        val raw = addr.address
        if (raw.size == 4) {
            val b0 = raw[0].toInt() and 0xFF
            val b1 = raw[1].toInt() and 0xFF
            // Reject VPN FakeIP 198.18.0.0/15
            if (b0 == 198 && (b1 == 18 || b1 == 19)) return true
        }
        return false
    }

    private fun openDirectSocket(host: String, targetPort: Int): Socket {
        if (targetPort !in ALLOWED_PORTS) {
            throw SecurityException("Port $targetPort not permitted")
        }
        val picked = pickPhysicalNetwork()
        if (picked != null && !lastBindBlockedByVpn) {
            val net = picked.first
            try {
                val addr = resolveDirectAddress(net, host)
                if (addr != null) {
                    if (addr.isLoopbackAddress || addr.isSiteLocalAddress || addr.isLinkLocalAddress) {
                        throw SecurityException("Private destination blocked")
                    }
                    val sock = net.socketFactory.createSocket()
                    sock.soTimeout = 30000
                    sock.connect(InetSocketAddress(addr, targetPort), 12000)
                    return sock
                }
            } catch (e: Throwable) {
                val msg = (e.message ?: "").lowercase()
                if (e is SecurityException && msg.contains("private destination")) throw e
                if (msg.contains("eperm") || msg.contains("operation not permitted")) {
                    lastBindBlockedByVpn = true
                }
                // Fall through to standard unbound socket so VPN's Iran-direct / split-tunnel rules work cleanly
            }
        }
        val fallback = Socket()
        fallback.soTimeout = 30000
        fallback.connect(InetSocketAddress(host, targetPort), 12000)
        return fallback
    }

    private fun handleClient(client: Socket) {
        var upstream: Socket? = null
        try {
            client.soTimeout = 30000
            val input = BufferedInputStream(client.getInputStream())
            val output = client.getOutputStream()

            val headerBytes = readHttpHeaders(input) ?: return
            val headerText = String(headerBytes, Charsets.ISO_8859_1)
            val lines = headerText.split("\r\n")
            if (lines.isEmpty()) return
            val reqLine = lines[0].trim()
            val parts = reqLine.split(" ")
            if (parts.size < 3) return
            val method = parts[0].uppercase()
            val target = parts[1]
            val version = parts[2]

            if (method == "CONNECT") {
                val idx = target.lastIndexOf(':')
                val host = if (idx > 0) target.substring(0, idx) else target
                val tPort = if (idx > 0) target.substring(idx + 1).toIntOrNull() ?: 443 else 443
                upstream = openDirectSocket(host, tPort)
                upstream.soTimeout = 0
                client.soTimeout = 0
                output.write("HTTP/1.1 200 Connection Established\r\n\r\n".toByteArray(Charsets.ISO_8859_1))
                output.flush()
                relayBidirectional(input, output, upstream.getInputStream(), upstream.getOutputStream())
            } else {
                // Plain HTTP request forwarded directly
                val uri = android.net.Uri.parse(target)
                val host = uri.host ?: return
                val tPort = if (uri.port > 0) uri.port else 80
                val rawPath = (uri.encodedPath?.ifEmpty { "/" } ?: "/") +
                    (uri.encodedQuery?.let { "?$it" } ?: "")
                upstream = openDirectSocket(host, tPort)
                val upOut = upstream.getOutputStream()
                val sb = StringBuilder()
                sb.append("$method $rawPath $version\r\n")
                for (i in 1 until lines.size) {
                    val ln = lines[i]
                    if (ln.isEmpty()) continue
                    if (ln.startsWith("Proxy-", ignoreCase = true)) continue
                    sb.append(ln).append("\r\n")
                }
                sb.append("\r\n")
                upOut.write(sb.toString().toByteArray(Charsets.ISO_8859_1))
                upOut.flush()
                upstream.soTimeout = 0
                client.soTimeout = 0
                relayBidirectional(input, output, upstream.getInputStream(), upOut)
            }
        } catch (_: Throwable) {
            try {
                client.getOutputStream().write(
                    "HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n".toByteArray(Charsets.ISO_8859_1)
                )
                client.getOutputStream().flush()
            } catch (_: Throwable) {
            }
        } finally {
            try {
                upstream?.close()
            } catch (_: Throwable) {
            }
            try {
                client.close()
            } catch (_: Throwable) {
            }
        }
    }

    private fun readHttpHeaders(input: InputStream): ByteArray? {
        val baos = ByteArrayOutputStream()
        var state = 0
        while (baos.size() < 16384) {
            val b = input.read()
            if (b == -1) return null
            baos.write(b)
            state = when {
                state == 0 && b == '\r'.code -> 1
                state == 1 && b == '\n'.code -> 2
                state == 2 && b == '\r'.code -> 3
                state == 3 && b == '\n'.code -> return baos.toByteArray()
                b == '\r'.code -> 1
                else -> 0
            }
        }
        return null
    }

    private fun relayBidirectional(
        clientIn: InputStream,
        clientOut: OutputStream,
        upIn: InputStream,
        upOut: OutputStream
    ) {
        val pump = ioExecutor.submit {
            copyStream(clientIn, upOut)
        }
        try {
            copyStream(upIn, clientOut)
        } finally {
            pump.cancel(true)
        }
    }

    private fun copyStream(src: InputStream, dst: OutputStream) {
        val buf = ByteArray(16384)
        try {
            while (true) {
                val n = src.read(buf)
                if (n <= 0) break
                dst.write(buf, 0, n)
                dst.flush()
            }
        } catch (_: Throwable) {
        }
    }
}
