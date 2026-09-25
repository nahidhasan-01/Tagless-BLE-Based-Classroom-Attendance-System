package com.classroom.student

import java.net.URI

object ServerAddress {
    fun normalize(raw: String): String {
        val uri = try { URI(raw.trim()) } catch (_: Exception) {
            throw IllegalArgumentException("Enter a valid server address.")
        }
        require(uri.scheme in setOf("http", "https") && !uri.host.isNullOrBlank()) {
            "Use a full http:// or https:// server address."
        }
        require(uri.userInfo == null && uri.query == null && uri.fragment == null &&
            (uri.path.isNullOrEmpty() || uri.path == "/")) {
            "Use the server address only, without a path, password or query."
        }
        require(uri.port == -1 || uri.port in 1..65535) { "The server port is invalid." }
        require(uri.scheme == "https" || uri.host.lowercase() in setOf("127.0.0.1", "localhost", "10.0.2.2")) {
            "Use HTTPS for a remote server, or http://127.0.0.1:3000 for USB testing."
        }
        return uri.toString().trimEnd('/')
    }
}
