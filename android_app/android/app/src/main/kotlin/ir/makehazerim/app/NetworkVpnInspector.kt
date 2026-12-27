package ir.makehazerim.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import java.net.NetworkInterface

class NetworkVpnInspector(private val context: Context) {
    fun inspect(): Map<String, Any> {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        var vpnActive = false
        var hasWifi = false
        var hasCellular = false
        var hasInternet = false
        var activeTransport = "بدون اتصال"
        var vpnInterfaceName = ""

        val allNetworks = cm.allNetworks
        for (net in allNetworks) {
            val caps = cm.getNetworkCapabilities(net) ?: continue
            if (caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                vpnActive = true
            }
            if (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) {
                hasWifi = true
            }
            if (caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) {
                hasCellular = true
            }
            if (caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)) {
                hasInternet = true
            }
        }

        val activeNet = cm.activeNetwork
        val activeCaps = if (activeNet != null) cm.getNetworkCapabilities(activeNet) else null
        if (activeCaps != null) {
            if (activeCaps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                vpnActive = true
                activeTransport = "VPN فعال"
            } else if (activeCaps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) {
                activeTransport = "Wi-Fi"
            } else if (activeCaps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) {
                activeTransport = "اینترنت همراه"
            } else if (activeCaps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) {
                activeTransport = "اترنت"
            }
        }

        try {
            val ifaces = NetworkInterface.getNetworkInterfaces()
            while (ifaces != null && ifaces.hasMoreElements()) {
                val iface = ifaces.nextElement()
                if (!iface.isUp || iface.isLoopback) continue
                val n = iface.name.lowercase()
                if (n.startsWith("tun") || n.startsWith("tap") || n.startsWith("ppp") || n.contains("wg")) {
                    vpnActive = true
                    vpnInterfaceName = iface.name
                    break
                }
            }
        } catch (_: Throwable) {
        }

        val proxyHost = System.getProperty("http.proxyHost") ?: System.getProperty("https.proxyHost") ?: ""
        val proxyPort = System.getProperty("http.proxyPort") ?: System.getProperty("https.proxyPort") ?: ""
        val systemProxy = if (proxyHost.isNotBlank() && proxyPort.isNotBlank()) "$proxyHost:$proxyPort" else ""

        val mode = when {
            vpnActive -> "vpn"
            systemProxy.isNotBlank() -> "proxy"
            hasInternet -> "direct"
            else -> "offline"
        }

        val detail = when (mode) {
            "vpn" -> if (vpnInterfaceName.isNotBlank()) "VPN فعال ($vpnInterfaceName)" else "VPN فعال (اندروید)"
            "proxy" -> "پراکسی سیستم ($systemProxy)"
            "direct" -> "اتصال مستقیم ($activeTransport) — بدون VPN"
            else -> "بدون اتصال اینترنت"
        }

        return mapOf(
            "viaVpn" to (vpnActive || systemProxy.isNotBlank()),
            "vpnActive" to vpnActive,
            "mode" to mode,
            "transport" to activeTransport,
            "hasWifi" to hasWifi,
            "hasCellular" to hasCellular,
            "hasInternet" to hasInternet,
            "vpnInterface" to vpnInterfaceName,
            "systemProxy" to systemProxy,
            "detail" to detail
        )
    }
}
