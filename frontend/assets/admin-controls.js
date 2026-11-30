"use strict";
const portalViews=['professors','students','enrollments','sessions','reports'];
let portal={courses:[],users:[],rooms:[],sessions:[],courseId:null,rows:[]};
const portalTitles={professors:'Professors',students:'Students',enrollments:'Enrollment',sessions:'Class sessions',reports:'Attendance reports'};
const portalDescriptions={professors:'Manage professor accounts and review their assigned courses.',students:'Manage student access, enrollment and attendance history.',enrollments:'Enroll existing students or change course membership. Recorded attendance is preserved.',sessions:'Schedule meetings and control their lifecycle across all courses. Times use Asia/Seoul.',reports:'Review saved and inferred attendance across all courses.'};
for(const name of portalViews){const b=document.createElement('button');b.className='nav-item';b.dataset.view=name;b.textContent=portalTitles[name];$('#navigation').append(b);}
const courseOptions=()=>'<option value="">Choose a course</option>'+portal.courses.map(c=>'<option value="'+c.course_id+'"'+(c.course_id===portal.courseId?' selected':'')+'>'+esc(c.course_code+' · '+c.course_name)+'</option>').join('');
const portalTable=(columns,rows)=>'<div class="table-scroll"><table><thead><tr>'+columns.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr></thead><tbody>'+(rows.length?rows.join(''):'<tr><td class="empty-cell" colspan="'+columns.length+'">No records to display.</td></tr>')+'</tbody></table></div>';
const td=x=>'<td>'+esc(x??'—')+'</td>';
const action=(name,id,text,extra='')=>'<button type="button" class="row-button" data-control="'+name+'" data-id="'+id+'" '+extra+'>'+esc(text)+'</button>';
function controlNotice(error){message(error.message||String(error),true);}
async function portalLoad(){const request=++generation,selected=view;$('#overview').hidden=true;$('#records').hidden=true;$('#create').hidden=true;$('#portal-controls').hidden=false;$('#portal-controls').replaceChildren();$('#title').textContent=portalTitles[view];$('#description').textContent=portalDescriptions[view];document.querySelectorAll('[data-view]').forEach(b=>{b.classList.toggle('selected',b.dataset.view===view);b.setAttribute('aria-current',b.dataset.view===view?'page':'false');});message('Loading…');try{const [courses,users,rooms,sessions]=await Promise.all([api('/courses'),api('/admin/users'),api('/classrooms'),api('/sessions')]);if(request!==generation||view!==selected||!token)return;portal={...portal,courses:courses.data,users:users.data,rooms:rooms.data,sessions:sessions.data};if(!portal.courses.some(c=>c.course_id===portal.courseId))portal.courseId=portal.courses[0]?.course_id||null;await portalRender(request);if(request===generation)message('');}catch(e){if(request===generation)controlNotice(e);}}
async function portalRender(request=generation){const root=$('#portal-controls');if(['professors','students'].includes(view)){const role=view==='professors'?'PROFESSOR':'STUDENT';const people=portal.users.filter(u=>u.role===role);root.innerHTML='<section class="panel"><div class="panel-heading"><h2>'+portalTitles[view]+' · '+people.length+'</h2><button class="button primary" data-control="new-account">Add '+(role==='PROFESSOR'?'professor':'student')+'</button></div><div class="panel-heading"><input id="people-search" placeholder="Search name or university ID" aria-label="Search people" type="search"></div><div id="people-table"></div></section>';portal.rows=people;renderPeople();return;}
root.innerHTML='<div class="course-toolbar"><div class="course-choice"><label for="control-course">Course</label><select id="control-course">'+courseOptions()+'</select></div>'+(view==='sessions'?'<button class="button primary" data-control="new-session">New session</button>':'')+'</div><div id="control-data"></div>';
if(!portal.courseId){$('#control-data').textContent='Create a course before managing classroom activity.';return;}
if(view==='enrollments'){const result=await api('/courses/'+portal.courseId+'/students');if(request!==generation||view!=='enrollments')return;portal.rows=result.data;const available=portal.users.filter(u=>u.role==='STUDENT'&&u.is_active&&!result.data.some(r=>r.user_id===u.user_id&&r.status==='ACTIVE'));$('#control-data').innerHTML='<section class="panel"><form id="enroll-form" class="panel-heading"><div><label for="enroll-id">Active student</label><select id="enroll-id" required><option value="">Choose a student</option>'+available.map(u=>'<option value="'+esc(u.university_id)+'">'+esc(u.full_name+' · '+u.university_id)+'</option>').join('')+'</select></div><button class="button primary" type="submit"'+(!available.length?' disabled':'')+'>Enroll student</button></form>'+portalTable(['Student','University ID','Enrollment','Actions'],result.data.map(r=>'<tr>'+td(r.full_name)+td(r.university_id)+td(r.status)+'<td>'+action(r.status==='ACTIVE'?'drop':'reinstate',r.user_id,r.status==='ACTIVE'?'Drop enrollment':'Reinstate')+'</td></tr>'))+'</section>';return;}
const meetings=portal.sessions.filter(s=>s.course_id===portal.courseId);$('#control-data').innerHTML='<section class="panel">'+portalTable(['Date','Time','Classroom','Status','Actions'],meetings.map(s=>{const room=portal.rooms.find(r=>r.classroom_id===s.classroom_id);let buttons=action('attendance',s.session_id,'Attendance');if(view==='sessions'){if(s.status==='SCHEDULED')buttons+=action('start',s.session_id,'Start')+action('cancel-session',s.session_id,'Cancel');if(s.status==='ACTIVE')buttons+=action('close-session',s.session_id,'Close');}return '<tr>'+td(s.session_date)+td(s.start_time.slice(0,5)+' – '+s.end_time.slice(0,5))+td(room?room.building_name+' · '+room.room_number:s.classroom_id)+td(s.status)+'<td class="control-buttons">'+buttons+'</td></tr>';}))+'</section>';}
function renderPeople(){const query=($('#people-search')?.value||'').toLowerCase();const people=portal.rows.filter(u=>(u.full_name+' '+u.university_id).toLowerCase().includes(query));const professors=view==='professors';$('#people-table').innerHTML=portalTable(['Name','University ID','Access',professors?'Assigned courses':'Enrollment','Actions'],people.map(u=>'<tr>'+td(u.full_name)+td(u.university_id)+td(u.is_active?(professors?'Active':'Enrolled'):'Inactive')+td(professors?(portal.courses.filter(c=>c.professor_id===u.user_id).map(c=>c.course_code).join(', ')||'No courses'):'Manage through Enrollment')+'<td>'+action('edit-account',u.user_id,'Edit / reset password')+(professors?'':action('student-history',u.user_id,'Attendance history'))+'</td></tr>'));}
function showControlDialog(title,html){$('#control-title').textContent=title;$('#control-content').innerHTML=html;$('#control-dialog').showModal();}
$('#control-close').addEventListener('click',()=>$('#control-dialog').close());
$('#portal-controls').addEventListener('input',e=>{if(e.target.id==='people-search')renderPeople();});
$('#portal-controls').addEventListener('change',async e=>{if(e.target.id==='control-course'){portal.courseId=Number(e.target.value)||null;await portalLoad();}});
$('#portal-controls').addEventListener('submit',async e=>{if(e.target.id!=='enroll-form')return;e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;try{await api('/courses/'+portal.courseId+'/enrollments',{method:'POST',body:{university_id:$('#enroll-id').value}});await portalLoad();message('Student enrolled.');}catch(error){controlNotice(error);}finally{button.disabled=false;}});
$('#portal-controls').addEventListener('click',async e=>{const b=e.target.closest('[data-control]');if(!b)return;const command=b.dataset.control,id=Number(b.dataset.id);b.disabled=true;const request=generation;try{if(['edit-account','new-account'].includes(command)){const role=view==='professors'?'PROFESSOR':'STUDENT';view='users';await load();await openEditor(command==='edit-account'?id:null);if(command==='new-account')$('#field-role').value=role;return;}
if(command==='new-session'){if(!portal.courseId)throw Error('Choose a course first.');showControlDialog('Schedule a class meeting','<form id="control-session-form"><div class="form-grid"><div><label for="meeting-date">Date</label><input id="meeting-date" name="session_date" type="date" required></div><div><label for="meeting-room">Classroom</label><select id="meeting-room" name="classroom_id" required>'+portal.rooms.map(r=>'<option value="'+r.classroom_id+'">'+esc(r.building_name+' · '+r.room_number)+'</option>').join('')+'</select></div><div><label for="meeting-start">Start time</label><input id="meeting-start" type="time" name="start_time" value="10:00" required></div><div><label for="meeting-end">End time</label><input id="meeting-end" type="time" name="end_time" value="11:30" required></div><div><label for="meeting-late">Late after (minutes)</label><input id="meeting-late" name="late_after_minutes" type="number" min="0" max="1440" value="10" required></div></div><p class="muted small">Times use Asia/Seoul. Attendance windows use the defaults of 10 minutes before and 20 minutes after.</p><p id="control-error" role="alert" class="error-text"></p><button class="button primary" type="submit">Create session</button></form>');return;}
if(command==='student-history'){const r=await api('/students/'+id+'/attendance-history');if(request!==generation||!token)return;showControlDialog(r.student.full_name+' · Attendance history',portalTable(['Course','Date','Status','Entry','Exit','Record'],r.data.map(x=>'<tr>'+td(x.session.course_code)+td(x.session.session_date)+td(x.status)+td(x.entry_time)+td(x.exit_time)+td(x.inferred?'Inferred':'Recorded')+'</tr>')));return;}
if(command==='attendance'){const r=await api('/sessions/'+id+'/attendance');if(request!==generation||!token)return;showControlDialog(r.session.course_code+' · '+r.session.session_date, '<p class="muted small">Missing attendance is pending until completion; inferred absences use the current roster. Missing times mean no time was recorded.</p>'+portalTable(['Student','University ID','Status','Entry','Exit','Record'],r.data.map(x=>'<tr>'+td(x.full_name)+td(x.university_id)+td(x.status)+td(x.entry_time)+td(x.exit_time)+td(x.inferred?'Inferred':'Recorded')+'</tr>')));return;}
if(['drop','reinstate'].includes(command)){if(command==='drop'&&!confirm('Drop this student from the selected course? Existing attendance will be preserved.'))return;await api('/courses/'+portal.courseId+'/enrollments/'+id,{method:'PATCH',body:{status:command==='drop'?'DROPPED':'ACTIVE'}});await portalLoad();message('Enrollment updated.');return;}
if(['start','close-session','cancel-session'].includes(command)){const operation={start:'start','close-session':'close','cancel-session':'cancel'}[command];if(!confirm(operation==='close'?'Close this session? This finalizes recorded exits and missing attendance becomes inferred absent.':operation==='cancel'?'Cancel this scheduled session?':'Start this class session now?'))return;await api('/sessions/'+id+'/'+operation,{method:'POST'});await portalLoad();message('Session updated.');}
}catch(error){controlNotice(error);}finally{b.disabled=false;}});
$('#control-content').addEventListener('submit',async e=>{if(e.target.id!=='control-session-form')return;e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;const body=Object.fromEntries(new FormData(e.target));body.course_id=portal.courseId;body.classroom_id=Number(body.classroom_id);body.late_after_minutes=Number(body.late_after_minutes);try{await api('/sessions',{method:'POST',body});$('#control-dialog').close();await portalLoad();message('Class session created.');}catch(error){$('#control-error').textContent=error.message;}finally{button.disabled=false;}});


// Course links have stable fragment URLs and support browser Back/Forward.
async function openCoursePage(identifier){
 const request=++generation;
 view='course-detail';
 $('#overview').hidden=true;$('#records').hidden=true;$('#create').hidden=true;
 $('#portal-controls').hidden=false;$('#portal-controls').replaceChildren();
 $('#title').textContent='Course details';$('#description').textContent='Professor and student enrollment information.';
 document.querySelectorAll('[data-view]').forEach(button=>{
  const selected=button.dataset.view==='courses';button.classList.toggle('selected',selected);
  button.setAttribute('aria-current',selected?'page':'false');
 });
 message('Loading course details?');
 try{
  const [courses,accounts,roster,meetings]=await Promise.all([api('/courses'),api('/admin/users'),api('/courses/'+identifier+'/students'),api('/sessions')]);
  if(request!==generation||!token)return;
  const course=courses.data.find(item=>item.course_id===identifier);
  if(!course)throw Error('Course not found.');
  const professor=accounts.data.find(user=>user.user_id===course.professor_id);
  const active=roster.data.filter(student=>student.status==='ACTIVE').length;
  $('#title').textContent=course.course_name;
  $('#description').textContent=course.course_code+' ? Course details';
  $('#portal-controls').innerHTML='<a class="button secondary" href="#courses">? Back to courses</a>'+
   '<section class="panel course-information"><h2>Course information</h2><dl class="course-details">'+
   '<div><dt>Course code</dt><dd>'+esc(course.course_code)+'</dd></div>'+
   '<div><dt>Professor</dt><dd>'+esc(professor?professor.full_name:'Unassigned')+'</dd></div>'+
   '<div><dt>Professor ID</dt><dd>'+esc(professor?.university_id||'?')+'</dd></div>'+
   '<div><dt>Semester</dt><dd>'+esc(course.semester||'?')+' ? '+esc(course.academic_year||'?')+'</dd></div></dl></section>'+
   '<section class="panel"><div class="panel-heading"><div><h2>Student roster ? '+active+' active</h2><p class="muted small">All enrolled students, including dropped enrollments.</p></div></div>'+
   portalTable(['Student','University ID','Enrollment'],roster.data.map(student=>'<tr>'+'<td><a class="course-detail-link" href="#student-'+student.user_id+'-course-'+identifier+'">'+esc(student.full_name)+'</a></td>'+td(student.university_id)+td(student.status)+'</tr>'))+'</section>';
  $('#portal-controls').insertAdjacentHTML('beforeend','<section class="panel"><div class="panel-heading"><h2>Course session history</h2></div>'+portalTable(['Date','Time','Status','Attendance'],meetings.data.filter(session=>session.course_id===identifier).map(session=>'<tr>'+td(session.session_date)+td(session.start_time+' - '+session.end_time)+td(session.status)+'<td>'+action('attendance',session.session_id,'View attendance')+'</td></tr>'))+'</section>');
  message('');
 }catch(error){if(request===generation)controlNotice(error);}
}
window.addEventListener('hashchange',()=>{
 if(!token)return;
 if(/^#account-[1-9][0-9]*(?:-course-[1-9][0-9]*)?$/.test(location.hash)){loadAccountRoute();}
 else if(/^#student-[1-9][0-9]*-course-[1-9][0-9]*$/.test(location.hash)){const parts=location.hash.match(/^#student-([0-9]+)-course-([0-9]+)$/);openStudentPage(Number(parts[1]),Number(parts[2]));}
 else if(/^#course-[1-9][0-9]*$/.test(location.hash))openCoursePage(Number(location.hash.slice(8)));
 else{view=location.hash==='#accounts'?'users':'courses';load();}
});
// Leaving a course detail page through sidebar navigation also clears its URL.
$('#navigation').addEventListener('click',event=>{
 if(event.target.closest('[data-view]') && (/^#(?:course-|student-|account-)/.test(location.hash))){
  history.replaceState(null,'',location.pathname+location.search);
  view=event.target.closest('[data-view]').dataset.view;
  load();
 }
},true);

async function openStudentPage(identifier,courseId,scoped=false){
 const request=++generation;view='student-detail';
 $('#overview').hidden=true;$('#records').hidden=true;$('#create').hidden=true;
 $('#portal-controls').hidden=false;$('#portal-controls').replaceChildren();
 $('#title').textContent='Student attendance';$('#description').textContent='Attendance history and recorded classroom movements.';
 message('Loading student attendance?');
 try{
  const result=await api('/students/'+identifier+'/attendance-history');
  if(request!==generation||!token)return;
  const history=scoped?result.data.filter(row=>row.session.course_id===courseId):result.data;
  const completed=history.filter(row=>row.session.status==='COMPLETED');
  const attended=completed.filter(row=>['PRESENT','LATE','LEFT_EARLY'].includes(row.status)).length;
  $('#title').textContent=result.student.full_name;
  $('#description').textContent='University ID: '+result.student.university_id+(scoped?' | Course attendance history':'');
  $('#portal-controls').innerHTML=(scoped?'<a class="button secondary" href="#account-'+identifier+'">Back to account courses</a>':'<a class="button secondary" href="#course-'+courseId+'">Back to course</a>')+
   '<div class="stats-grid student-attendance-stats">'+[['Total sessions',history.filter(row=>row.session.status!=='CANCELLED').length],['Completed sessions',completed.length],['Total attended',attended],['Late attended',completed.filter(row=>row.status==='LATE').length],['Absent',completed.filter(row=>row.status==='ABSENT').length],['Attendance rate',completed.length?Math.round(attended/completed.length*100)+'%':'N/A'],['Suspected cheating',history.filter(row=>row.suspected_cheating).length],['Absent by professor',history.filter(row=>row.professor_marked_absent).length]].map(([name,value])=>'<article class="stat-card"><span>'+esc(name)+'</span><strong>'+esc(value)+'</strong></article>').join('')+'</div>'+
   '<p class="muted small">'+(scoped?'History covers only the selected course.':'History covers all courses.')+' Attendance rate counts present, late and left early in completed meetings. Excused meetings remain in the denominator. Inferred results use the saved session roster when available, otherwise the current roster.</p>'+
   '<section class="panel"><div class="panel-heading"><h2>Attendance history ? '+history.length+' meetings</h2></div>'+
   portalTable(['Course','Date','Session','Attendance','Entry','Exit','Record','Professor marked absent','Suspected cheating','Reason / recorded by','Action','Movement history'],history.map(row=>'<tr><td><a class="course-detail-link" href="#course-'+row.session.course_id+'">'+esc(row.session.course_code)+'</a></td>'+td(row.session.session_date)+td(row.session.status)+td(row.status)+td(row.entry_time)+td(row.exit_time)+td(row.inferred?'Inferred':'Recorded')+td(row.professor_marked_absent?'Yes':'No')+td(row.suspected_cheating?'Flagged':'No flag')+td(row.decision?row.decision.reason+' / '+row.decision.recorded_by+' ('+row.decision.actor_role+')':'No reason recorded')+'<td>'+(['ACTIVE','COMPLETED'].includes(row.session.status)?'<button class="row-button" data-decision-session="'+row.session.session_id+'" data-student="'+identifier+'" data-course="'+courseId+'" data-status="'+esc(row.status)+'" data-cheating="'+(row.suspected_cheating?'1':'0')+'">Record decision</button>':'')+'</td><td>'+(row.movements?.length?'<details><summary>'+row.movements.length+' events</summary><ol>'+row.movements.map(event=>'<li>'+esc(event.event_type.replaceAll('_',' '))+' ? '+esc(event.occurred_at)+'</li>').join('')+'</ol></details>':'No recorded movements')+'</td></tr>'))+'</section>';
  message('');
 }catch(error){if(request===generation)controlNotice(error);}
}

$('#portal-controls').addEventListener('click',event=>{
 const button=event.target.closest('[data-decision-session]');if(!button)return;
 showControlDialog('Record attendance decision','<form id="attendance-decision-form" data-session="'+button.dataset.decisionSession+'" data-student="'+button.dataset.student+'" data-course="'+button.dataset.course+'"><label for="decision-status">Attendance</label><select id="decision-status" name="status">'+['PRESENT','LATE','ABSENT','LEFT_EARLY','EXCUSED'].map(status=>'<option'+(status===button.dataset.status?' selected':'')+'>'+status+'</option>').join('')+'</select><label for="decision-cheating"><input id="decision-cheating" type="checkbox"'+(button.dataset.cheating==='1'?' checked':'')+'> Flag suspected cheating</label><p class="muted small">A flag records a concern; it does not establish misconduct. Saving records your administrator role.</p><label for="decision-reason">Reason (required)</label><textarea id="decision-reason" minlength="3" maxlength="1000" required></textarea><p id="decision-error" role="alert" class="error-text"></p><button type="submit" class="button primary">Save decision</button></form>');
});
$('#control-content').addEventListener('submit',async event=>{
 if(event.target.id!=='attendance-decision-form')return;event.preventDefault();
 const form=event.target,button=form.querySelector('button');button.disabled=true;
 try{await api('/sessions/'+form.dataset.session+'/students/'+form.dataset.student+'/decision',{method:'PUT',body:{status:$('#decision-status').value,suspected_cheating:$('#decision-cheating').checked,reason:$('#decision-reason').value}});$('#control-dialog').close();await openStudentPage(Number(form.dataset.student),Number(form.dataset.course),location.hash.startsWith('#account-'));}
 catch(error){$('#decision-error').textContent=error.message;}finally{button.disabled=false;}
});

async function loadAccountRoute(){
 const parts=location.hash.match(/^#account-([0-9]+)(?:-course-([0-9]+))?$/);
 if(!parts)return;
 const identifier=Number(parts[1]),courseId=Number(parts[2]);
 if(courseId){await openStudentPage(identifier,courseId,true);return;}
 const request=++generation;view='account-detail';
 $('#overview').hidden=true;$('#records').hidden=true;$('#create').hidden=true;
 $('#portal-controls').hidden=false;$('#portal-controls').replaceChildren();
 $('#title').textContent='Account courses';$('#description').textContent='';
 document.querySelectorAll('[data-view]').forEach(button=>{button.classList.toggle('selected',button.dataset.view==='users');button.setAttribute('aria-current',button.dataset.view==='users'?'page':'false');});
 message('Loading account courses...');
 try{
  const result=await api('/admin/users/'+identifier+'/courses');
  if(request!==generation||!token)return;
  $('#title').textContent=result.account.full_name;
  $('#description').textContent=result.account.university_id+' | '+result.account.role+' | '+(result.account.is_active?'Active':'Inactive');
  $('#portal-controls').innerHTML='<a class="button secondary" href="#accounts">Back to accounts</a>'+
   '<div class="stats-grid student-attendance-stats"><article class="stat-card"><span>'+(result.account.role==='PROFESSOR'?'Assigned courses':'Active courses')+'</span><strong>'+result.course_count+'</strong></article></div>'+
   '<section class="panel"><div class="panel-heading"><div><h2>Courses</h2><p class="muted small">Click a student course to see attendance for that course. Dropped enrollments remain visible for reference.</p></div></div>'+
   portalTable(['Course code','Course','Professor','Semester','Membership'],result.data.map(course=>'<tr>'+td(course.course_code)+'<td><a class="course-detail-link" href="'+(result.account.role==='STUDENT'?'#account-'+identifier+'-course-':'#course-')+course.course_id+'">'+esc(course.course_name)+'</a></td>'+td(course.professor_name+' ('+course.professor_university_id+')')+td((course.semester||'')+' '+(course.academic_year||''))+td(course.enrollment_status)+'</tr>'))+'</section>';
  message('');
 }catch(error){if(request===generation)controlNotice(error);}
}
