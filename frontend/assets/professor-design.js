"use strict";
const statusStyles={PRESENT:'present',ACTIVE:'present',APPROVED:'present',OPEN:'present',RECENT:'present',LATE:'late',LEFT_EARLY:'late',PENDING:'pending',SCHEDULED:'pending',FLAGGED:'late',STALE:'late',ABSENT:'absent',DROPPED:'absent',REJECTED:'absent',INACTIVE:'neutral',CANCELLED:'neutral',COMPLETED:'neutral',EXCUSED:'neutral',ARCHIVED:'neutral',MAINTENANCE:'late',NEVER_REPORTED:'neutral',TIMEZONE_UNKNOWN:'neutral',TIME_UNKNOWN:'neutral'};
const primaryLabels=new Set(['name','full name','student','account','course','course name','course code','university id','university_id','role','access','status','attendance','enrollment','date','actions','action']);
primaryLabels.add('time');primaryLabels.add('classroom');
let polishScheduled=false;
function polishTables(){
 polishScheduled=false;
 document.querySelectorAll('#workspace table, #student-history-dialog table, #professor-dialog table').forEach(table=>{
  table.classList.add('responsive-records');
  const headings=Array.from(table.querySelectorAll('thead th')).map(th=>th.textContent.trim());
  table.querySelectorAll('tbody tr').forEach(row=>{
   if(row.dataset.polished)return;
   const cells=Array.from(row.children).filter(cell=>cell.tagName==='TD');
   if(cells.some(cell=>cell.colSpan>1))return;
   row.dataset.polished='true';let secondary=0;
   cells.forEach((cell,index)=>{
    const heading=headings[index]||'Details';cell.dataset.label=heading;
    if(headings.length>4&&!primaryLabels.has(heading.toLowerCase())){cell.classList.add('secondary-cell');secondary++;}
    if(!cell.children.length){const text=cell.textContent.trim(),key=text.toUpperCase().replaceAll(' ','_');if(statusStyles[key]){const badge=document.createElement('span');badge.className='status-pill '+statusStyles[key];badge.textContent=text;cell.replaceChildren(badge);}}
   });
   if(secondary){const control=document.createElement('td');control.className='mobile-disclosure';const button=document.createElement('button');button.type='button';button.className='mobile-details-button';button.textContent='Show more details';button.setAttribute('aria-expanded','false');button.addEventListener('click',()=>{const expanded=row.classList.toggle('details-expanded');button.setAttribute('aria-expanded',String(expanded));button.textContent=expanded?'Show fewer details':'Show more details';});control.append(button);row.append(control);}
  });
 });
 const active=document.querySelector('#professor-navigation [aria-current="page"]');if(active?.closest('details'))active.closest('details').open=true;
}
const observer=new MutationObserver(()=>{if(!polishScheduled){polishScheduled=true;requestAnimationFrame(polishTables);}});
observer.observe(document.querySelector('#workspace'),{childList:true,subtree:true});observer.observe(document.querySelector('#student-history-dialog'),{childList:true,subtree:true});observer.observe(document.querySelector('#professor-dialog'),{childList:true,subtree:true});polishTables();
