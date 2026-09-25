package com.classroom.student

import android.app.Activity
import android.os.Bundle
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.InputType
import android.view.View
import android.view.WindowInsets
import android.widget.*
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private val state get() = application as StudentApplication
    private val executor = Executors.newSingleThreadExecutor()
    private lateinit var body: LinearLayout
    private var busy = false
    private var tab = "Home"
    private var message = ""
    private var generation = 0
    private val blue = Color.rgb(49,92,245)
    private val ink = Color.rgb(25,37,64)
    private fun dp(n:Int) = (n * resources.displayMetrics.density).toInt()
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        render()
        if (state.login != null && state.data == null) refresh()
    }
    override fun onDestroy() { generation++; executor.shutdownNow(); super.onDestroy() }
    private fun background(block: () -> Any?, done: (Any?) -> Unit) {
        busy = true
        val ticket = generation
        render()
        executor.execute {
            val result = runCatching(block)
            runOnUiThread {
                if (isDestroyed || ticket != generation) return@runOnUiThread
                busy = false
                result.fold({ done(it) }, {
                    if (it is ApiException && it.status == 401) state.clearSession()
                    message = it.message ?: "Something went wrong. Please try again."
                    render()
                })
            }
        }
    }
    private fun render() {
        val scroll = ScrollView(this).apply { setBackgroundColor(Color.rgb(246,248,252)); isFillViewport = true }
        body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24),dp(28),dp(24),dp(28))
        }
        scroll.addView(body)
        scroll.setOnApplyWindowInsetsListener { v, insets ->
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                v.setPadding(bars.left,bars.top,bars.right,bars.bottom)
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(insets.systemWindowInsetLeft,insets.systemWindowInsetTop,insets.systemWindowInsetRight,insets.systemWindowInsetBottom)
            }
            insets
        }
        setContentView(scroll)
        text("Classroom.",30,true)
        text("STUDENT PORTAL",12,true,blue)
        gap(24)
        if (message.isNotEmpty()) { text(message,15,false,Color.rgb(163,52,36)); gap(16) }
        if (busy) { body.addView(ProgressBar(this)); text("Connecting…",14); return }
        if (state.login == null) loginScreen() else dashboard()
    }
    private fun loginScreen() {
        text("Welcome back",26,true)
        text("Sign in to see your classes and attendance.",16)
        gap(24)
        text("Student ID",14,true)
        val id = input("e.g. S1003",InputType.TYPE_CLASS_TEXT)
        text("Password",14,true)
        val password = input("Your account password",InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD)
        password.isSaveEnabled = false
        password.importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
        gap(8)
        button("Sign in") {
            val username = id.text.toString().trim()
            val secret = password.text.toString()
            if (username.isEmpty() || secret.isEmpty()) {
                Toast.makeText(this,"Enter your student ID and password.",Toast.LENGTH_LONG).show()
            } else {
                val address = state.address
                message = ""
                password.text.clear()
                background({ ApiClient(address).login(username,secret) }) {
                    state.login = it as Login
                    refresh()
                }
            }
        }
        text("Use the password you set on your computer with Set Password.cmd.",14)
        gap(28)
        text("Server connection",18,true)
        text("For USB testing, keep the address below and run Connect Android Phone.cmd on your computer.",14)
        val server = input("Server address",InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
        server.setText(state.address)
        button("Save server address",false) {
            try {
                state.rememberAddress(ServerAddress.normalize(server.text.toString()))
                Toast.makeText(this,"Server address saved.",Toast.LENGTH_SHORT).show()
            } catch (e: IllegalArgumentException) { server.error = e.message }
        }
    }
    private fun dashboard() {
        val student = state.login!!.student
        text(student.name,24,true)
        text("Student ID · ${student.universityId}",15)
        gap(16)
        val nav = LinearLayout(this)
        listOf("Home","Courses","Attendance").forEach { name ->
            nav.addView(Button(this).apply {
                text = name; isAllCaps = false; setTextColor(if(tab == name) blue else ink)
                setOnClickListener { tab = name; message = ""; render() }
            },LinearLayout.LayoutParams(0,dp(54),1f))
        }
        body.addView(nav)
        gap(20)
        val data = state.data
        if (data == null) text("Your information has not loaded yet.",16)
        else when(tab) {
            "Home" -> {
                text("Your classroom, at a glance",22,true)
                card("${data.courses.size} enrolled courses","Check upcoming sessions and your recorded attendance.")
                text("Class sessions",20,true)
                if(data.meetings.isEmpty()) text("No sessions available for your courses yet.",16)
                data.meetings.forEach { card(it.courseName,"${it.date} · ${it.start}\n${it.status.replace('_',' ')}") }
                card("BLE attendance · next stage","Automatic classroom detection is not enabled in this version.")
            }
            "Courses" -> {
                text("My courses",22,true)
                if(data.courses.isEmpty()) text("You are not enrolled in a course yet. Ask your professor to enroll your student ID.",16)
                data.courses.forEach { card(it.name,"${it.code}\n${it.semester}") }
            }
            else -> {
                text("My attendance",22,true)
                if(data.attendance.isEmpty()) text("No attendance records available yet.",16)
                data.attendance.forEach {
                    card(it.courseName,"${it.date} · ${it.status.replace('_',' ')}\nEntry: ${it.entry ?: "Not recorded"}\nExit: ${it.exit ?: "Not recorded"}" +
                        if(it.inferred) "\nStatus inferred from the session; no attendance record was saved." else "")
                }
            }
        }
        gap(20)
        button("Refresh",false) { refresh() }
        button("Sign out",false) {
            val token = state.login!!.token
            val address = state.address
            state.clearSession(); message = ""
            background({
                try { ApiClient(address).logout(token); true } catch (_: Exception) { false }
            }) {
                message = if(it == true) "Signed out." else "Signed out on this phone. The server could not be reached; its token will expire automatically."
                render()
            }
        }
    }
    private fun refresh() {
        val token = state.login?.token ?: return
        val address = state.address
        message = ""
        background({ ApiClient(address).load(token) }) { state.data = it as StudentData; render() }
    }
    private fun input(hintText:String,type:Int): EditText {
        val field = EditText(this).apply {
            hint = hintText; inputType = type; setSingleLine(true); textSize = 16f
            isSaveEnabled = false
            setPadding(dp(12),dp(10),dp(12),dp(10))
        }
        body.addView(field,LinearLayout.LayoutParams(-1,dp(56)).apply { bottomMargin = dp(16) })
        return field
    }
    private fun button(label:String,primary:Boolean = true,click:()->Unit) {
        body.addView(Button(this).apply {
            text = label; isAllCaps = false; textSize = 16f
            setTextColor(if(primary) Color.WHITE else blue)
            background = GradientDrawable().apply { setColor(if(primary) blue else Color.rgb(232,238,255)); cornerRadius = dp(12).toFloat() }
            setOnClickListener { click() }
        },LinearLayout.LayoutParams(-1,dp(52)).apply { bottomMargin = dp(12) })
    }
    private fun text(value:String,size:Int,bold:Boolean = false,color:Int = ink) {
        body.addView(TextView(this).apply {
            text = value; textSize = size.toFloat(); setTextColor(color)
            if(bold) setTypeface(typeface,Typeface.BOLD)
            setLineSpacing(dp(3).toFloat(),1f)
        },LinearLayout.LayoutParams(-1,-2).apply { bottomMargin = dp(8) })
    }
    private fun card(title:String,description:String) {
        val parent = body
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(18),dp(18),dp(18),dp(18))
            background = GradientDrawable().apply { setColor(Color.WHITE); cornerRadius = dp(16).toFloat() }
        }
        parent.addView(card,LinearLayout.LayoutParams(-1,-2).apply { topMargin = dp(8); bottomMargin = dp(14) })
        body = card; text(title,18,true); text(description,15); body = parent
    }
    private fun gap(height:Int) { body.addView(View(this),LinearLayout.LayoutParams(1,dp(height))) }
}
