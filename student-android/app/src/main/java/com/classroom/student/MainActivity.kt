package com.classroom.student

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.bluetooth.BluetoothManager
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.bluetooth.le.BluetoothLeAdvertiser
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.ParcelUuid
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.InputType
import android.view.View
import android.view.Gravity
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
    private var foreground = false
    private var attendanceToken: String? = null
    private var tokenLoading = false
    private var advertiser: BluetoothLeAdvertiser? = null
    private var advertisingCallback: AdvertiseCallback? = null
    private var attendanceStatus = "Enable Bluetooth attendance to check in automatically while UniCheck is open."
    private var attendanceStatusView: TextView? = null
    private val blue = Color.rgb(49,92,245)
    private val ink = Color.rgb(25,37,64)
    private fun dp(n:Int) = (n * resources.displayMetrics.density).toInt()
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        render()
        if (state.login != null && state.data == null) refresh()
    }
    override fun onDestroy() { generation++; executor.shutdownNow(); super.onDestroy() }
    override fun onResume() {
        super.onResume()
        foreground = true
        startAttendance()
    }
    override fun onPause() {
        foreground = false
        stopAttendance()
        super.onPause()
    }
    private fun attendancePermissions() = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S)
        arrayOf(Manifest.permission.BLUETOOTH_ADVERTISE, Manifest.permission.BLUETOOTH_CONNECT)
    else emptyArray()

    private fun setAttendanceStatus(value: String) {
        attendanceStatus = value
        attendanceStatusView?.text = value
    }

    private fun attendancePreference(login: Login) = "enabled:${state.address}:${login.student.userId}"

    private fun setAttendanceEnabled(enabled: Boolean) {
        val login = state.login ?: return
        getSharedPreferences("attendance", MODE_PRIVATE).edit()
            .putBoolean(attendancePreference(login), enabled).apply()
        if (enabled) {
            val missing = attendancePermissions().filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
            if (missing.isNotEmpty()) requestPermissions(missing.toTypedArray(), 10)
            else startAttendance()
        } else {
            stopAttendance()
            setAttendanceStatus("Bluetooth attendance is off.")
        }
        render()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 10) startAttendance()
    }

    @SuppressLint("MissingPermission")
    private fun startAttendance() {
        val login = state.login ?: return
        if (!foreground || advertisingCallback != null || tokenLoading ||
            !getSharedPreferences("attendance", MODE_PRIVATE).getBoolean(attendancePreference(login), false)) return
        if (attendancePermissions().any { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }) {
            setAttendanceStatus("Allow Nearby devices permission to use Bluetooth attendance.")
            return
        }
        val adapter = getSystemService(BluetoothManager::class.java)?.adapter
        if (adapter == null || !adapter.isEnabled) {
            setAttendanceStatus("Turn on Bluetooth, then tap Enable / retry.")
            return
        }
        val radio = adapter.bluetoothLeAdvertiser
        if (radio == null) {
            setAttendanceStatus("Bluetooth LE advertising is unavailable on this phone.")
            return
        }
        val token = attendanceToken
        if (token == null) {
            val address = state.address
            tokenLoading = true
            setAttendanceStatus("Setting up Bluetooth attendance…")
            executor.execute {
                val result = runCatching { ApiClient(address).attendanceToken(login.token) }
                runOnUiThread {
                    tokenLoading = false
                    if (isDestroyed || state.login != login) return@runOnUiThread
                    result.fold({ attendanceToken = it; startAttendance() }, {
                        setAttendanceStatus(it.message ?: "Attendance setup failed. Tap Enable / retry.")
                    })
                }
            }
            return
        }
        val callback = object : AdvertiseCallback() {
            override fun onStartSuccess(settingsInEffect: AdvertiseSettings) {
                if (advertisingCallback === this) setAttendanceStatus("Bluetooth attendance is on. Keep UniCheck open.")
            }
            override fun onStartFailure(errorCode: Int) {
                if (advertisingCallback !== this) return
                advertisingCallback = null
                advertiser = null
                setAttendanceStatus("Could not start Bluetooth attendance (error $errorCode). Tap Enable / retry.")
            }
        }
        try {
            val data = AdvertiseData.Builder().addServiceUuid(ParcelUuid.fromString(token)).build()
            val settings = AdvertiseSettings.Builder()
                .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY)
                .setConnectable(false).build()
            advertisingCallback = callback
            advertiser = radio
            radio.startAdvertising(settings, data, callback)
        } catch (_: IllegalArgumentException) {
            stopAttendance()
            setAttendanceStatus("The server returned an invalid Bluetooth attendance token.")
        } catch (_: SecurityException) {
            stopAttendance()
            setAttendanceStatus("Allow Nearby devices permission to use Bluetooth attendance.")
        }
    }

    @SuppressLint("MissingPermission")
    private fun stopAttendance() {
        val callback = advertisingCallback ?: return
        advertisingCallback = null
        try { advertiser?.stopAdvertising(callback) } catch (_: SecurityException) {}
        advertiser = null
        setAttendanceStatus("Bluetooth attendance paused.")
    }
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
                    if (it is ApiException && it.status == 401) {
                        stopAttendance()
                        attendanceToken = null
                        state.clearSession()
                    }
                    message = it.message ?: "Something went wrong. Please try again."
                    render()
                })
            }
        }
    }
    private fun render() {
        attendanceStatusView = null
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
        body.addView(LinearLayout(this).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(ImageView(this@MainActivity).apply {
                setImageResource(R.drawable.unicheck_logo)
                scaleType = ImageView.ScaleType.FIT_CENTER
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                background = GradientDrawable().apply {
                    setColor(Color.rgb(241, 243, 246))
                    cornerRadius = dp(10).toFloat()
                }
            }, LinearLayout.LayoutParams(dp(42), dp(42)))
            addView(TextView(this@MainActivity).apply {
                setText(R.string.app_name)
                textSize = 30f
                setTextColor(ink)
                setTypeface(typeface, Typeface.BOLD)
            }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                marginStart = dp(10)
            })
        })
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
                    startAttendance()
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
        text("Bluetooth attendance",16,true)
        attendanceStatusView = TextView(this).apply {
            text = attendanceStatus
            textSize = 14f
            setTextColor(ink)
            body.addView(this)
        }
        button("Enable / retry",false) { setAttendanceEnabled(true) }
        button("Turn off Bluetooth attendance",false) { setAttendanceEnabled(false) }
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
            stopAttendance()
            attendanceToken = null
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
