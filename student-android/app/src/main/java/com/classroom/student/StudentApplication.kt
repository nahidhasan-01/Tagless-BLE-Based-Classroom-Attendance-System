package com.classroom.student

import android.app.Application

class StudentApplication: Application() {
    // Tokens and student data intentionally live only in process memory.
    var login: Login? = null
    var data: StudentData? = null
    var address: String = "http://127.0.0.1:3000"
    override fun onCreate() {
        super.onCreate()
        address = getSharedPreferences("connection", MODE_PRIVATE)
            .getString("server", "http://127.0.0.1:3000")!!
    }
    fun rememberAddress(value: String) {
        address = value
        getSharedPreferences("connection", MODE_PRIVATE).edit().putString("server", value).apply()
    }
    fun clearSession() { login = null; data = null }
}
