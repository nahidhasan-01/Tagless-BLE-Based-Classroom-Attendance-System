package com.classroom.student

import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URLEncoder

data class Student(val userId: Int, val universityId: String, val name: String)
data class Login(val token: String, val student: Student)
data class Course(val id: Int, val code: String, val name: String, val semester: String)
data class Meeting(val id: Int, val courseId: Int, val courseName: String, val date: String, val start: String, val status: String)
data class Attendance(val meetingId: Int, val courseName: String, val date: String, val status: String,
    val entry: String?, val exit: String?, val inferred: Boolean)
data class StudentData(val courses: List<Course>, val meetings: List<Meeting>, val attendance: List<Attendance>)
class ApiException(val status: Int, message: String): Exception(message)

class ApiClient(address: String) {
    val baseUrl = ServerAddress.normalize(address)

    private fun request(path: String, token: String? = null, method: String = "GET", form: String? = null): JSONObject {
        val connection = URI(baseUrl + "/api" + path).toURL().openConnection() as HttpURLConnection
        try {
            connection.requestMethod = method
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 10_000
            connection.readTimeout = 15_000
            connection.setRequestProperty("Accept", "application/json")
            if (token != null) connection.setRequestProperty("Authorization", "Bearer $token")
            if (form != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
                connection.outputStream.use { it.write(form.toByteArray(Charsets.UTF_8)) }
            }
            val status = connection.responseCode
            val stream = if (status in 200..299) connection.inputStream else connection.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: "{}"
            val json = try { JSONObject(text) } catch (_: Exception) {
                throw ApiException(status, "The server returned an unexpected response.")
            }
            if (status !in 200..299) throw ApiException(status, json.optString("error", "The request failed."))
            return json
        } catch (error: ApiException) { throw error
        } catch (_: IOException) {
            throw ApiException(0, "Cannot reach the server. Start the backend and run Connect Android Phone.cmd with your phone connected by USB.")
        } finally { connection.disconnect() }
    }

    fun login(universityId: String, password: String): Login {
        val form = "username=" + URLEncoder.encode(universityId, "UTF-8") +
            "&password=" + URLEncoder.encode(password, "UTF-8")
        val result = request("/auth/login", method = "POST", form = form)
        val token = result.getString("access_token")
        try {
            val profile = request("/auth/me", token).getJSONObject("data")
            if (profile.getString("role") != "STUDENT") {
                throw ApiException(403, "This app is for students. Professors use the web dashboard.")
            }
            return Login(token, Student(profile.getInt("user_id"), profile.getString("university_id"), profile.getString("full_name")))
        } catch (error: Exception) {
            try { logout(token) } catch (_: Exception) { }
            throw error
        }
    }

    fun logout(token: String) { request("/auth/logout", token, "POST") }

    fun attendanceToken(token: String): String =
        request("/me/attendance-token", token, "POST").getJSONObject("data").getString("student_token")

    fun load(token: String): StudentData {
        val courses = request("/courses", token).getJSONArray("data").objects().map {
            Course(it.getInt("course_id"), it.getString("course_code"), it.getString("course_name"), it.optional("semester") ?: "")
        }
        val meetings = request("/sessions", token).getJSONArray("data").objects().map {
            Meeting(it.getInt("session_id"), it.getInt("course_id"), it.getString("course_name"),
                it.getString("session_date"), it.getString("start_time"), it.getString("status"))
        }
        val attendance = request("/me/attendance", token).getJSONArray("data").objects().map {
            val session = it.getJSONObject("session")
            Attendance(session.getInt("session_id"), session.getString("course_name"),
                session.getString("session_date"), it.getString("status"), it.optional("entry_time"),
                it.optional("exit_time"), it.optBoolean("inferred", false))
        }
        return StudentData(courses, meetings, attendance)
    }
}
private fun JSONArray.objects(): List<JSONObject> = (0 until length()).map { getJSONObject(it) }
private fun JSONObject.optional(key: String): String? = if (isNull(key) || !has(key)) null else getString(key)
