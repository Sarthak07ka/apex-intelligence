import React,{useEffect,useRef,useState} from 'react';
import {ArrowRight,Search,X} from 'lucide-react';
import {domains} from './workspaceRoutes.js';

export default function WorkspaceCommand({onPick}) {
  const dialog = useRef(null);
  const input = useRef(null);
  const [query,setQuery] = useState('');
  const [active,setActive] = useState(0);
  const matches = domains.flatMap(domain=>domain.sections.map(section=>({...section,domain:domain.id,group:domain.label})))
    .filter(item=>`${item.group} ${item.label}`.toLowerCase().includes(query.trim().toLowerCase()));
  function open() {
    if (!dialog.current || dialog.current.open) return;
    setQuery('');setActive(0);
    dialog.current.showModal();
    input.current?.focus();
  }
  useEffect(() => {
    const onKey = event => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase()==='k') {
        event.preventDefault();
        open();
      }
    };
    document.addEventListener('keydown',onKey);
    return ()=>document.removeEventListener('keydown',onKey);
  },[]);
  function pick(section) {
    if (!section) return;
    dialog.current.close();
    onPick(section.domain,section.id);
  }
  return <>
    <button className="desk-command-trigger" type="button" onClick={open} aria-label="Find a workspace">
      <Search size={16}/><span>Find workspace</span><kbd>⌘ K</kbd>
    </button>
    <dialog className="desk-command" ref={dialog} aria-label="Find a workspace" onClick={event=>{
      if (event.target === dialog.current) dialog.current.close();
    }}>
      <section><div className="desk-command-input">
        <Search size={19}/><input ref={input} aria-label="Search workspaces" placeholder="Search workspaces…" value={query}
          onChange={event=>{setQuery(event.target.value);setActive(0);}}
          onKeyDown={event=>{
            if (event.key==='ArrowDown' || event.key==='ArrowUp') {
              event.preventDefault();
              const next = Math.max(0,Math.min(matches.length-1,active+(event.key==='ArrowDown' ? 1 : -1)));
              setActive(next);
              dialog.current.querySelector(`[data-index="${next}"]`)?.scrollIntoView({block:'nearest'});
            } else if (event.key==='Enter') {event.preventDefault();pick(matches[active]);}
          }}/>
        <button type="button" aria-label="Close workspace search" onClick={()=>dialog.current.close()}><X size={18}/></button>
      </div>
      <div className="desk-command-list">{matches.length ? matches.map((item,index)=>
        <button key={`${item.domain}/${item.id}`} type="button" data-index={index} data-active={index===active}
          onPointerEnter={()=>setActive(index)} onClick={()=>pick(item)}>
          <span>{item.label}<small>{item.group}</small></span><ArrowRight size={15}/>
        </button>) : <p>No workspaces match.</p>}</div></section>
    </dialog>
  </>;
}
