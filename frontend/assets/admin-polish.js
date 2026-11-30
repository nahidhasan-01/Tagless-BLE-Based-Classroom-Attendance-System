"use strict";
// Native disclosures retain keyboard support and keep the menu compact.
document.querySelectorAll('.navigation-group').forEach((group,index)=>{
 const section=document.createElement('details');section.className='navigation-section';section.open=index===0;
 const summary=document.createElement('summary');summary.textContent=group.querySelector('.navigation-heading').textContent;
 const items=document.createElement('div');items.className='navigation-items';
 group.querySelectorAll('[data-view]').forEach(button=>items.append(button));section.append(summary,items);group.replaceWith(section);
});
document.querySelector('#navigation').addEventListener('click',event=>{
 const button=event.target.closest('[data-view]');if(!button)return;
 const selected=button.closest('.navigation-section');
 document.querySelectorAll('.navigation-section').forEach(group=>group.open=group===selected);
});
const statusStyles={PRESENT:'present',ACTIVE:'present',ENROLLED:'present',APPROVED:'present',OPEN:'present',RECENT:'present',LATE:'late',LEFT_EARLY:'late',PENDING:'pending',SCHEDULED:'pending',FLAGGED:'late',STALE:'late',ABSENT:'absent',DROPPED:'absent',REJECTED:'absent',INACTIVE:'neutral',CANCELLED:'neutral',COMPLETED:'neutral',EXCUSED:'neutral',ARCHIVED:'neutral',MAINTENANCE:'late',NEVER_REPORTED:'neutral',TIMEZONE_UNKNOWN:'neutral',TIME_UNKNOWN:'neutral'};
const primaryLabels=new Set(['name','full name','student','account','course','course name','course code','university id','university_id','role','access','status','attendance','enrollment','date','actions','action']);
let polishScheduled=false;
function polishTables(){
 polishScheduled=false;
 document.querySelectorAll('#workspace table, #control-dialog table').forEach(table=>{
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
 const active=document.querySelector('#navigation [aria-current="page"]');if(active?.closest('details'))active.closest('details').open=true;
}
const observer=new MutationObserver(()=>{if(!polishScheduled){polishScheduled=true;requestAnimationFrame(polishTables);}});
observer.observe(document.querySelector('#workspace'),{childList:true,subtree:true});observer.observe(document.querySelector('#control-dialog'),{childList:true,subtree:true});polishTables();
