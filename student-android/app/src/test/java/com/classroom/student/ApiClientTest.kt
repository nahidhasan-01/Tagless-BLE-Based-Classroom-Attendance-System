package com.classroom.student

import java.net.ServerSocket
import java.net.InetAddress
import kotlin.concurrent.thread
import java.net.URLDecoder
import org.junit.Assert.*
import org.junit.Test

class ApiClientTest {
    @Test fun serverAddressesRequireSecureRemoteConnections() {
        assertEquals("http://127.0.0.1:3000", ServerAddress.normalize(" http://127.0.0.1:3000/ "))
        assertEquals("https://school.example", ServerAddress.normalize("https://school.example"))
        listOf("http://school.example","http://192.168.1.2:3000","https://user:pass@school.example","https://school.example/api","https://school.example?token=x","file:///etc/passwd","http://127.0.0.1:0").forEach {
            assertThrows(IllegalArgumentException::class.java) { ServerAddress.normalize(it) }
        }
    }
    private fun server(action: (ApiClient, MutableList<String>, MutableMap<String,String>) -> Unit) {
        val requests = mutableListOf<String>()
        val replies = mutableMapOf(
            "/api/auth/login" to """{"access_token":"test-token"}""",
            "/api/auth/me" to """{"data":{"user_id":4,"university_id":"S1003","full_name":"Test Student","role":"STUDENT"}}""",
            "/api/auth/logout" to """{"message":"Logged out."}""",
            "/api/courses" to """{"data":[{"course_id":1,"course_code":"SE","course_name":"Lab","semester":"Fall"}]}""",
            "/api/sessions" to """{"data":[{"session_id":1,"course_id":1,"course_name":"Lab","session_date":"2026-09-23","start_time":"10:00:00","status":"ACTIVE"}]}""",
            "/api/me/attendance" to """{"data":[{"session":{"session_id":1,"course_name":"Lab","session_date":"2026-09-23"},"status":"PENDING","entry_time":null,"exit_time":null,"inferred":true}]}"""
        )
        val http = ServerSocket(0, 10, InetAddress.getByName("127.0.0.1"))
        val worker = thread(isDaemon = true) {
            while(!http.isClosed) {
                val socket = try { http.accept() } catch (_: Exception) { break }
                socket.use {
                    it.soTimeout = 5000
                    val reader = it.getInputStream().bufferedReader()
                    val line = reader.readLine().split(' ')
                    val headers = mutableMapOf<String,String>()
                    while(true) {
                        val header = reader.readLine() ?: break
                        if(header.isEmpty()) break
                        headers[header.substringBefore(':').lowercase()] = header.substringAfter(':').trim()
                    }
                    val chars = CharArray(headers["content-length"]?.toInt() ?: 0)
                    var count = 0
                    while(count < chars.size) {
                        val n = reader.read(chars,count,chars.size-count)
                        if(n < 0) break
                        count += n
                    }
                    val path = line[1]
                    synchronized(requests) { requests.add("${line[0]} $path|${headers["authorization"]}|${String(chars)}") }
                    val authorized = path == "/api/auth/login" || headers["authorization"] == "Bearer test-token"
                    val response = (if(authorized) replies[path] ?: "{}" else """{"error":"Login expired."}""").toByteArray()
                    val output = it.getOutputStream()
                    output.write(("HTTP/1.1 " + (if(authorized) "200 OK" else "401 Unauthorized") +
                        "\r\nContent-Type: application/json\r\nContent-Length: ${response.size}\r\nConnection: close\r\n\r\n").toByteArray())
                    output.write(response)
                    output.flush()
                }
            }
        }
        try { action(ApiClient("http://127.0.0.1:${http.localPort}"),requests,replies) }
        finally { http.close(); worker.join(5000) }
    }
    @Test fun loginEncodesCredentialsAndLoadsOnlyOwnAttendance() = server { api,requests,_ ->
        val login = api.login("S1003","space + & = password")
        assertEquals("S1003", login.student.universityId)
        val body = requests.first().substringAfterLast('|').split('&').associate {
            val pair=it.split('=',limit=2)
            URLDecoder.decode(pair[0],"UTF-8") to URLDecoder.decode(pair[1],"UTF-8")
        }
        assertEquals("space + & = password",body["password"])
        val data = api.load(login.token)
        assertEquals(1,data.courses.size)
        assertNull(data.attendance.single().entry)
        assertNull(data.attendance.single().exit)
        assertTrue(data.attendance.single().inferred)
        assertTrue(requests.any { it.startsWith("GET /api/me/attendance|Bearer test-token|") })
        api.logout(login.token)
        assertTrue(requests.last().startsWith("POST /api/auth/logout|Bearer test-token|"))
    }
    @Test fun professorTokenIsRevokedAndRejected() = server { api,requests,replies ->
        replies["/api/auth/me"] = """{"data":{"role":"PROFESSOR"}}"""
        val error = assertThrows(ApiException::class.java) { api.login("P001","test") }
        assertEquals(403,error.status)
        assertTrue(requests.last().startsWith("POST /api/auth/logout|"))
    }
    @Test fun expiredTokenAndMalformedResponsesAreHandled() = server { api,_,replies ->
        assertEquals(401, assertThrows(ApiException::class.java) { api.load("expired") }.status)
        replies["/api/auth/login"] = "<html>Bad gateway</html>"
        assertTrue(assertThrows(ApiException::class.java) { api.login("id","password") }.message!!.contains("unexpected"))
    }
}
