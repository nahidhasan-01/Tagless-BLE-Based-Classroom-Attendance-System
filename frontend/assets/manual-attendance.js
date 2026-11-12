"use strict";
let manualSession=null,manualSaving=false;
function manualBusy(value){const editable=state.report&&['ACTIVE','COMPLETED'].includes(state.report.session.status)&&state.report.data.length>0;$('#manual-attendance-fields').disabled=value||manualSaving||!editable;}
function clearManualAttendance(){manualSession=null;$('#manual-student').replaceChildren();$('#manual-reason').value='';$('#manual-status').value='PRESENT';$('#manual-attendance-fields').disabled=true;$('#manual-attendance-message').textContent='Choose an active or completed class meeting to record attendance.';}
function renderManualAttendance(){
 const report=state.report,select=$('#manual-student');
 const changed=manualSession!==report?.session.session_id;
 const selected=changed?'':select.value;
 manualSession=report?.session.session_id||null;
 select.innerHTML='<option value="">Choose a student</option>'+(report?.data||[]).map(row=>'<option value="'+row.student_id+'">'+esc(row.full_name+' ('+row.university_id+') - '+human(row.status))+'</option>').join('');
 if((report?.data||[]).some(row=>String(row.student_id)===selected))select.value=selected;
 if(changed){$('#manual-reason').value='';$('#manual-status').value='PRESENT';}
 const editable=report&&['ACTIVE','COMPLETED'].includes(report.session.status);
 $('#manual-attendance-message').textContent=!editable?'Choose an active or completed class meeting to record attendance.':!report.data.length?'No students in this meeting.':report.session.status==='COMPLETED'?'Completed meeting: saving will correct this student\'s attendance.':'Select a student, choose their status and explain the manual entry.';
 manualBusy(state.busy);
}
$('#manual-student').addEventListener('change',()=>{const row=state.report?.data.find(row=>String(row.student_id)===$('#manual-student').value);$('#manual-status').value=row&&['PRESENT','LATE','ABSENT','LEFT_EARLY','EXCUSED'].includes(row.status)?row.status:'PRESENT';$('#manual-reason').value='';});
$('#manual-attendance-form').addEventListener('submit',async event=>{
 event.preventDefault();if(manualSaving||state.busy||!manualSession||!state.token)return;
 const session=manualSession,student=Number($('#manual-student').value),requestToken=state.token;
 if(!state.report?.data.some(row=>row.student_id===student))return;
 const body={status:$('#manual-status').value,reason:$('#manual-reason').value.trim()};
 if(body.reason.length<3){$('#manual-attendance-message').textContent='Enter a reason of at least 3 characters.';return;}
 manualSaving=true;manualBusy(true);$('#manual-attendance-message').textContent='Saving attendance...';
 try{await api('/sessions/'+session+'/students/'+student+'/decision',{method:'PUT',body});
  if(state.token!==requestToken)return;
  $('#manual-reason').value='';
  if(await loadAll())notice('Manual attendance saved.');
 }catch(error){if(state.token===requestToken){$('#manual-attendance-message').textContent=error.message;notice(error.message,true);}}
 finally{manualSaving=false;manualBusy(state.busy);}
});
