"use strict";
const $ = selector => document.querySelector(selector);
const state = { token: null, user: null, courses: [], rooms: [], sessions: [], roster: [], report: null, summary: null, courseId: null, sessionId: null, view: "overview", busy: false, version: 0 };
const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]));
const initials = name => String(name || "?").split(/\s+/).slice(0,2).map(word => word[0]).join("").toUpperCase();
const human = value => String(value || "").toLowerCase().replaceAll("_", " ");
const badge = value => '<span class="badge ' + esc(String(value || "").toLowerCase()) + '">' + esc(human(value)) + "</span>";
const student = row => '<div class="student-cell"><span class="student-avatar">' + esc(initials(row.full_name)) + '</span><button type="button" class="student-name student-history-link" data-action="history" data-id="' + (row.user_id ?? row.student_id) + '">' + esc(row.full_name) + "</button></div>";
const empty = (columns, title, description) => '<tr><td colspan="' + columns + '" class="empty-cell"><strong>' + esc(title) + "</strong>" + esc(description || "") + "</td></tr>";
const course = () => state.courses.find(item => item.course_id === state.courseId);
const meetings = () => state.sessions.filter(item => item.course_id === state.courseId);
function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value + "T12:00:00");
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString("en-GB", {day:"numeric",month:"short",year:"numeric"});
}
function timeValue(value) { return value ? String(value) : "—"; }
function notice(message, error=false) {
  $("#notice").textContent = message;
  $("#notice").className = "notice" + (error ? " error" : "");
  $("#notice").hidden = !message;
}
function loginError(message) {
  $("#login-error").textContent = message;
  $("#login-error").hidden = !message;
}
function signedOut(message="") {
  if($("#required-password-dialog")?.open)$("#required-password-dialog").close();
  state.version++;
  historyRequest++;
  $("#history-content").replaceChildren();
  state.token = null;
  state.user = null;
  state.courses = []; state.sessions = []; state.rooms = []; state.roster = [];
  state.report = null; state.summary = null; state.courseId = null; state.sessionId = null;
  state.busy = false;state.view="overview";
  if(typeof clearProfessor==='function')clearProfessor();
  document.querySelectorAll("dialog[open]").forEach(dialog => dialog.close());
  if(typeof clearManualAttendance==="function")clearManualAttendance();
  $("#workspace").hidden = true;
  $("#login-screen").hidden = false;
  $("#password").value = "";
  $("#attendance-body").replaceChildren(); $("#roster-body").replaceChildren(); $("#sessions-body").replaceChildren();
  $("#course-select").replaceChildren(); $("#session-select").replaceChildren();
  loginError(message);
  $("#username").focus();
}
async function api(path, options={}) {
  const token = options.token === undefined ? state.token : options.token;
  const headers = new Headers();
  if (token) headers.set("Authorization", "Bearer " + token);
  let body = options.body;
  if (body && !(body instanceof URLSearchParams)) {
    headers.set("Content-Type", "application/json"); body = JSON.stringify(body);
  }
  let response;
  try { response = await fetch("/api" + path, {method: options.method || "GET", headers, body, cache:"no-store"}); }
  catch { throw new Error("Cannot reach the server. Check that Start Backend.cmd is running, then try again."); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && token && state.token === token) signedOut("Your login expired. Please sign in again.");
    let message = data.error || "The request could not be completed.";
    if (data.details?.length) message += " " + data.details.map(item => item.msg).join(" ");
    throw new Error(message);
  }
  return data;
}
function busy(value) {
  state.busy = value;
  if(typeof manualBusy==="function")manualBusy(value);
  document.querySelectorAll("#workspace button:not(#logout), #workspace select").forEach(item => item.disabled = value);
  if (!value) {
    $("#new-session").disabled = !course();
    $("#enroll-student").disabled = !course();
    $("#course-select").disabled = !state.courses.length;
    $("#session-select").disabled = !meetings().length;
  }
}
function showView(view) {
  if(view!==state.view)notice('');
  state.view = view;
  $('.course-toolbar').hidden=['overview','courses','objections','exports'].includes(view);
  if(typeof professorNav==='function')professorNav(view);
  if(typeof professorViews!=='undefined' && professorViews.includes(view)){showProfessorView(view);return;}
  if($('#professor-view'))$('#professor-view').hidden=true;
  const copy = {
    attendance: ["Attendance","YOUR CLASS, AT A GLANCE","Choose a class meeting to see who was there."],
    students: ["Students","THE PEOPLE IN YOUR CLASS","Keep your course roster up to date."],
    sessions: ["Class sessions","MAKE ROOM FOR LEARNING","Plan and manage each meeting of your course."]
  }[view];
  $("#page-title").textContent = copy[0]; $("#section-kicker").textContent = copy[1]; $("#page-description").textContent = copy[2];
  ["attendance","students","sessions"].forEach(name => $("#" + name + "-view").hidden = name !== view || state.busy);
  document.querySelectorAll("[data-view]").forEach(button => {
    const selected = button.dataset.view === view;
    button.classList.toggle("selected", selected);
    if (selected) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
  });
}
function movementCell(row, session, allowActions = true) {
  const labels = {FIRST_ENTRY:"First entry",TEMPORARY_EXIT:"Temporary exit",RE_ENTRY:"Re-entry",FINAL_EXIT:"Final exit"};
  const events = row.movements || [];
  let html = events.length ? '<details class="movement-history"><summary>' + esc(labels[row.movement_state] || "History") + ' / ' + events.length + '</summary><ol>' + events.map(item => '<li><strong>' + esc(labels[item.event_type]) + '</strong><br><time>' + esc(item.occurred_at) + '</time><br><small>' + (item.source === "BLE" ? "Bluetooth detected" : "Staff recorded") + '</small></li>').join('') + '</ol></details>' : '<span class="record-label">' + (row.entry_time ? "No movement history" : "Not entered") + '</span>';
  if (session.status === "COMPLETED" && row.entry_time && !row.final_exit_time) html += '<div class="record-label">Session closed - final exit not recorded</div>';
  if (allowActions && session.status === "ACTIVE" && !row.final_exit_time) {
    const outside = row.movement_state === "TEMPORARY_EXIT";
    const entered = Boolean(row.entry_time);
    const action = outside || !entered ? "ENTRY" : "EXIT";
    const label = outside ? "Record re-entry" : entered ? "Record temporary exit" : "Record first entry";
    html += '<button class="row-button movement-button" data-action="movement" data-id="' + row.student_id + '" data-status="' + action + '">' + label + '</button>';
  }
  return html;
}
function exitTimeCell(row) {
  const finalExit = row.final_exit_time || row.exit_time;
  if (finalExit) return esc(timeValue(finalExit));
  if (row.temporary_exit_time) {
    return esc(timeValue(row.temporary_exit_time)) + '<br><small>Temporary exit</small>';
  }
  return esc(timeValue(null));
}
function renderAttendance() {
  if(typeof renderManualAttendance==="function")renderManualAttendance();
  const report = state.report, summary = state.summary;
  for (const key of ["total","present","late","absent"]) $("#stat-" + key).textContent = summary ? summary[key === "total" ? "total_students" : key] : "—";
  $("#attendance-context").textContent = report ? formatDate(report.session.session_date) + " · " + human(report.session.status) : "No class meeting selected";
  $("#attendance-count").textContent = report ? report.data.length : "0";
  const query = $("#attendance-search").value.trim().toLowerCase();
  const rows = (report?.data || []).filter(row => (row.full_name + " " + row.university_id).toLowerCase().includes(query));
  $("#attendance-body").innerHTML = !report ? empty(7, meetings().length ? "Choose a class meeting" : "No class meetings yet", course() ? "Create a session to start organizing attendance." : "No courses are assigned to this account.") :
    !report.data.length ? empty(7, "No students in this session", "Enroll students in this course to build its roster.") :
    !rows.length ? empty(7, "No matching students", "Try a different name or student ID.") :
    rows.map(row => "<tr><td>" + student(row) + '</td><td class="student-id">' + esc(row.university_id) + "</td><td>" + badge(row.status) +
      '</td><td class="time-cell">' + esc(timeValue(row.entry_time)) + '</td><td class="time-cell">' + exitTimeCell(row) +
      '</td><td>' + movementCell(row, report.session) + '</td><td><span class="record-label">' + (row.inferred ? "Inferred" : "Recorded") + "</span></td></tr>").join("");
  const pending = summary?.pending || 0;
  $("#report-note").textContent = pending ? pending + " student" + (pending === 1 ? " is" : "s are") + " pending. Absence is inferred only after completion." :
    "Inferred results use the saved session roster when available, otherwise the current roster.";
  $("#attendance-footer").textContent = report ? "Showing " + rows.length + " of " + report.data.length + " students" : "No session data";
}
function renderRoster() {
  const query = $("#roster-search").value.trim().toLowerCase();
  const rows = state.roster.filter(row => (row.full_name + " " + row.university_id).toLowerCase().includes(query));
  $("#roster-count").textContent = state.roster.filter(row => row.status === "ACTIVE").length + " active";
  $("#roster-body").innerHTML = !rows.length ? empty(4, state.roster.length ? "No matching students" : "Your roster is empty", course() ? "Enroll an existing student by their university ID." : "No courses are assigned to this account.") :
    rows.map(row => "<tr><td>" + student(row) + '</td><td class="student-id">' + esc(row.university_id) + "</td><td>" + badge(row.status) +
      '</td><td><button type="button" class="row-button ' + (row.status === "ACTIVE" ? "danger" : "") + '" data-action="enrollment" data-id="' + row.user_id +
      '" data-status="' + (row.status === "ACTIVE" ? "DROPPED" : "ACTIVE") + '">' + (row.status === "ACTIVE" ? "Drop enrollment" : "Reinstate") + "</button></td></tr>").join("");
}
function renderSessions() {
  const rows = meetings();
  $("#session-count").textContent = rows.length + " meetings";
  $("#sessions-body").innerHTML = !rows.length ? empty(5,"No class meetings yet",course() ? "Create your first session using the button above." : "No courses are assigned to this account.") :
    rows.map(row => {
      const room = state.rooms.find(item => item.classroom_id === row.classroom_id);
      let actions = '<button class="row-button" data-action="view" data-id="' + row.session_id + '">Attendance</button>';
      if (row.status === "SCHEDULED") actions += '<button class="row-button" data-action="start" data-id="' + row.session_id + '">Start</button><button class="row-button danger" data-action="cancel" data-id="' + row.session_id + '">Cancel</button>';
      if (row.status === "ACTIVE") actions += '<button class="row-button" data-action="close" data-id="' + row.session_id + '">Close session</button>';
      return "<tr><td>" + esc(formatDate(row.session_date)) + '</td><td class="time-cell">' + esc(row.start_time.slice(0,5) + " – " + row.end_time.slice(0,5)) +
        '</td><td class="student-id">' + esc(room ? room.building_name + " · " + room.room_number : "Room " + row.classroom_id) +
        "</td><td>" + badge(row.status) + '</td><td><div class="row-actions">' + actions + "</div></td></tr>";
    }).join("");
}
function render() {
  $("#course-select").innerHTML = state.courses.length ? state.courses.map(row => '<option value="' + row.course_id + '">' + esc(row.course_name) + "</option>").join("") : '<option value="">No assigned courses</option>';
  if (state.courseId) $("#course-select").value = state.courseId;
  const selected = course();
  $("#course-meta").textContent = selected ? [selected.course_code, selected.semester, selected.academic_year].filter(Boolean).join(" · ") : "";
  $(".course-symbol").textContent = selected ? initials(selected.course_name) : "—";
  $("#session-select").innerHTML = meetings().length ? meetings().map(row => '<option value="' + row.session_id + '">' + esc(formatDate(row.session_date) + " · " + row.start_time.slice(0,5)) + "</option>").join("") : '<option value="">No sessions</option>';
  if (state.sessionId) $("#session-select").value = state.sessionId;
  renderAttendance(); renderRoster(); renderSessions();
  if(typeof renderCheckin==='function')renderCheckin();
}
async function loadAll() {
  const version = ++state.version;
  busy(true); $("#loading").hidden = false; showView(state.view);
  state.roster = []; state.report = null; state.summary = null;
  try {
    const [courses, rooms, sessions, objections, catalog] = await Promise.all([api("/courses"), api("/classrooms"), api("/sessions"),api("/correction-requests"),api("/professor/courses")]);
    if (version !== state.version) return false;
    state.objections=objections.data;state.catalog=catalog.data;
    if(typeof updateProfessorBadges==='function')updateProfessorBadges();
    state.courses = courses.data; state.rooms = rooms.data; state.sessions = sessions.data;
    if(typeof applyProfessorHash==='function')applyProfessorHash();
    if (!course()) state.courseId = state.courses[0]?.course_id || null;
    if (!meetings().some(row => row.session_id === state.sessionId)) state.sessionId = meetings()[0]?.session_id || null;
    if (state.courseId) {
      const calls = [api("/courses/" + state.courseId + "/students")];
      if (state.sessionId) calls.push(api("/sessions/" + state.sessionId + "/attendance"), api("/sessions/" + state.sessionId + "/summary"));
      const [roster, report, summary] = await Promise.all(calls);
      if (version !== state.version) return false;
      state.roster = roster.data; state.report = report || null; state.summary = summary?.summary || null;
    }
    $("#last-updated").textContent = "Updated " + new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});
    return true;
  } catch (error) {
    if (version === state.version && state.token) notice(error.message, true);
    return false;
  } finally {
    if (version === state.version) { render(); busy(false); $("#loading").hidden = true; showView(state.view); }
  }
}
$("#login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button");
  button.disabled = true; button.textContent = "Signing in…"; loginError("");
  try {
    const result = await api("/auth/login", {method:"POST",token:null,body:new URLSearchParams({username:$("#username").value.trim(),password:$("#password").value})});
    state.token = result.access_token;
    const resultUser = await api("/auth/me");
    if (!["PROFESSOR","ADMIN"].includes(resultUser.data.role)) {
      await api("/auth/logout").catch(() => {});
      signedOut("This dashboard is for professors and administrators. Sign in with a professor account, such as P001.");
      return;
    }
    state.user = resultUser.data;
    if(await checkRequiredPassword())return;
    $("#admin-link").hidden = state.user.role !== "ADMIN";
    $("#profile-name").textContent = state.user.full_name;
    $("#profile-role").textContent = human(state.user.role);
    const avatar = $("#avatar");
    avatar.textContent = initials(state.user.full_name);
    if (state.user.role === "PROFESSOR" && state.user.university_id === "P001") {
      const portrait = new Image();
      portrait.alt = "";
      portrait.className = "profile-portrait";
      portrait.addEventListener("load", () => {
        if (state.user === resultUser.data) avatar.replaceChildren(portrait);
      }, {once: true});
      portrait.src = "/assets/rajendra-dhakal.jpg";
    }
    $("#password").value = ""; $("#login-screen").hidden = true; $("#workspace").hidden = false;
    notice(""); await loadAll();
  } catch (error) { signedOut(error.message); }
  finally { button.disabled = false; button.innerHTML = 'Sign in <span aria-hidden="true">→</span>'; }
});
$("#logout").addEventListener("click", async () => {
  const token = state.token;
  signedOut();
  try { await api("/auth/logout", {method:"POST",token}); }
  catch { loginError("Signed out here. The server could not confirm logout; the previous session will expire automatically."); }
});
document.querySelectorAll("[data-view]").forEach(button => button.addEventListener("click", () => showView(button.dataset.view)));
$("#refresh").addEventListener("click", () => { notice(""); loadAll(); });
$("#course-select").addEventListener("change", event => { state.courseId = Number(event.target.value); state.sessionId = null; notice(""); loadAll(); });
$("#session-select").addEventListener("change", event => { state.sessionId = Number(event.target.value); notice(""); loadAll(); });
$("#attendance-search").addEventListener("input", renderAttendance);
$("#roster-search").addEventListener("input", renderRoster);
document.querySelectorAll(".close-dialog").forEach(button => button.addEventListener("click", () => button.closest("dialog").close()));
function openForm(selector) {
  const dialog = $(selector);
  dialog.querySelector(".form-error").hidden = true;
  dialog.querySelector("form").dataset.course = state.courseId;
  dialog.showModal();
}
$("#new-session").addEventListener("click", () => {
  if (!course()) return;
  $("#session-course-name").textContent = course().course_name;
  $("#session-date").value = new Intl.DateTimeFormat("en-CA", {timeZone:"Asia/Seoul",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
  $("#classroom").innerHTML = state.rooms.map(room => '<option value="' + room.classroom_id + '">' + esc(room.building_name + " · Room " + room.room_number) + "</option>").join("");
  openForm("#session-dialog");
});
$("#enroll-student").addEventListener("click", () => {
  if (!course()) return;
  $("#enroll-course-name").textContent = course().course_name;
  $("#student-id").value = ""; openForm("#enroll-dialog");
});
async function submitForm(event, action) {
  event.preventDefault();
  const form = event.currentTarget, button = form.querySelector('[type="submit"]'), error = form.querySelector(".form-error");
  button.disabled = true; error.hidden = true;
  try { await action(form); }
  catch (failure) { error.textContent = failure.message; error.hidden = false; }
  finally { button.disabled = false; }
}
$("#session-form").addEventListener("submit", event => submitForm(event, async form => {
  const data = Object.fromEntries(new FormData(form));
  for (const key of ["classroom_id","late_after_minutes","attendance_window_before_minutes","attendance_window_after_minutes"]) data[key] = Number(data[key]);
  data.course_id = Number(form.dataset.course);
  const response = await api("/sessions", {method:"POST",body:data});
  state.sessionId = response.data.session_id; $("#session-dialog").close(); showView("sessions");
  if (await loadAll()) notice("Session created. Start it when you are ready to begin the class.");
}));
$("#enroll-form").addEventListener("submit", event => submitForm(event, async form => {
  await api("/courses/" + form.dataset.course + "/enrollments", {method:"POST",body:{university_id:$("#student-id").value.trim()}});
  $("#enroll-dialog").close();
  if (await loadAll()) notice("Student enrolled successfully.");
}));
$("#workspace").addEventListener("click", async event => {
  const button = event.target.closest("button[data-action]");
  if (!button || state.busy) return;
  const {action, id, status} = button.dataset;
  if (action === "history") { await openStudentHistory(id); return; }
  if (action === "movement") {
    if (!confirm(button.textContent + " for this student now? This is a manual professor record.")) return;
    busy(true); notice("");
    try {
      await api("/sessions/" + state.sessionId + "/students/" + id + "/movements", {method:"POST",body:{action:status,request_id:crypto.randomUUID()}});
      if (await loadAll()) notice("Movement recorded.");
    } catch (error) { if (state.token) { notice(error.message,true); busy(false); } }
    return;
  }
  if (action === "view") { state.sessionId = Number(id); showView("attendance"); await loadAll(); return; }
  if (action === "cancel" && !confirm("Cancel this scheduled class meeting? It cannot be reopened.")) return;
  if (action === "close" && !confirm("Close this class meeting? It cannot be reopened. Any unreversed temporary exit becomes final at its recorded departure time. Missing exit times remain unknown.")) return;
  if (action === "enrollment" && status === "DROPPED" && !confirm("Drop this student's enrollment? Existing attendance records will be kept.")) return;
  busy(true); notice("");
  try {
    if (action === "enrollment") await api("/courses/" + state.courseId + "/enrollments/" + id, {method:"PATCH",body:{status}});
    else await api("/sessions/" + id + "/" + action, {method:"POST"});
    if (await loadAll()) notice(action === "enrollment" ? "Enrollment updated." : "Session " + ({start:"started",close:"closed",cancel:"cancelled"}[action]) + ".");
  } catch (error) { if (state.token) { notice(error.message,true); busy(false); } }
});
$("#today").textContent = new Date().toLocaleDateString("en-GB", {timeZone:"Asia/Seoul",weekday:"long",day:"numeric",month:"long",year:"numeric"});


let historyRequest = 0;
$("#student-history-dialog").addEventListener("close", () => { historyRequest++; $("#history-content").replaceChildren(); });
async function openStudentHistory(id) {
  const request = ++historyRequest, version = state.version;
  const dialog = $("#student-history-dialog"), content = $("#history-content");
  $("#history-title").textContent = "Student attendance history";
  $("#history-subtitle").textContent = "Attendance across your courses";
  content.textContent = "Loading history...";
  dialog.showModal();
  try {
    const result = await api("/students/" + id + "/attendance-history");
    if (request !== historyRequest || version !== state.version || !dialog.open || !state.token) return;
    $("#history-title").textContent = result.student.full_name;
    $("#history-subtitle").textContent = "Student ID: " + result.student.university_id + " | " + result.scope;
    result.data=result.data.filter(row=>row.session.course_id===state.courseId);
    $('#history-subtitle').textContent='Student ID: '+result.student.university_id+' | '+(course()?.course_name||'Selected course');
    const completed = result.data.filter(row => row.session.status === "COMPLETED");
    const count = status => completed.filter(row => row.status === status).length;
    const cheatingCount = completed.filter(row => row.suspected_cheating === true).length;
    const summary = '<div class="history-summary">' + completed.length + ' completed sessions | Present: ' + count("PRESENT") + ' | Late: ' + count("LATE") + ' | Absent: ' + count("ABSENT") + ' | Cheating: ' + cheatingCount + ' | Excused: ' + count("EXCUSED") + '</div>';
    const note = '<p class="muted small">Inferred results use the saved session roster when available, otherwise the current course roster. They are not saved attendance records. Scheduled and cancelled sessions are excluded from the summary.</p>';
    content.innerHTML = summary + note + (!result.data.length ? '<p>No attendance history is available for this student in your courses.</p>' :
      '<div class="table-scroll"><table><thead><tr><th>Date / course</th><th>Session</th><th>Attendance</th><th>First entry</th><th>Final exit</th><th>Movements</th><th>Record</th><th>Decision / reason</th></tr></thead><tbody>' + result.data.map(row =>
        '<tr><td><strong>' + esc(formatDate(row.session.session_date)) + '</strong><br>' + esc(row.session.course_name) + '<br><small>' + esc(row.session.start_time + " - " + row.session.end_time) + '</small></td><td>' + badge(row.session.status) + '</td><td>' + badge(row.status) + '</td><td>' + esc(timeValue(row.entry_time)) + '</td><td>' + esc(timeValue(row.final_exit_time)) + '</td><td>' + movementCell(row, row.session, false) + '</td><td>' + (row.inferred ? "Inferred" : "Recorded") + '</td><td>' + esc(row.decision?row.decision.reason+' / '+row.decision.recorded_by:'No reason recorded') + '</td></tr>'
      ).join('') + '</tbody></table></div>');
  } catch (error) {
    if (request === historyRequest && dialog.open && state.token) content.textContent = error.message;
  }
}
