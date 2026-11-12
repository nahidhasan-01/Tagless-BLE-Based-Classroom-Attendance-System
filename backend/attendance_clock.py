"""Attendance window calculations use the application's Asia/Seoul fixed UTC+9 time."""
from datetime import datetime,timedelta,timezone
SEOUL=timezone(timedelta(hours=9))
def now_seoul():
    return datetime.now(SEOUL)
def window_info(session,now=None):
    now=now or now_seoul()
    start=datetime.fromisoformat(session['session_date']+'T'+session['start_time']).replace(tzinfo=SEOUL)
    opens=start-timedelta(minutes=session['attendance_window_before_minutes'])
    closes=start+timedelta(minutes=session['attendance_window_after_minutes'])
    late=start+timedelta(minutes=session['late_after_minutes'])
    state='OPEN' if session['status']=='ACTIVE' and opens<=now<=closes else 'NOT_STARTED' if session['status']=='SCHEDULED' else 'BEFORE_WINDOW' if session['status']=='ACTIVE' and now<opens else 'WINDOW_CLOSED' if session['status']=='ACTIVE' else 'SESSION_CLOSED'
    return {'opens_at':opens.isoformat(),'closes_at':closes.isoformat(),'late_at':late.isoformat(),'server_now':now.isoformat(),'state':state}
