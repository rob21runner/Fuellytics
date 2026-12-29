/* Reusable select-only combobox. Native select retains its value and change
   semantics; dynamic options/hide/disabled state are mirrored automatically. */
(function(){
    'use strict';
    let sequence=0, active=null;
    const instances=new WeakMap();
    function enhance(select, label){
        if(instances.has(select))return instances.get(select);
        const id=select.id||('fuel-picker-'+(++sequence));
        select.id=id;
        const wrapper=document.createElement('div');wrapper.className='fuel-form-picker';
        select.before(wrapper);wrapper.append(select);
        select.classList.add('fuel-picker-native');select.setAttribute('aria-hidden','true');select.tabIndex=-1;
        const trigger=document.createElement('button');trigger.type='button';trigger.id=id+'Trigger';trigger.className='fuel-picker-trigger';
        trigger.setAttribute('role','combobox');trigger.setAttribute('aria-haspopup','listbox');trigger.setAttribute('aria-expanded','false');
        const text=document.createElement('span');text.id=id+'Value';
        trigger.append(text);
        trigger.insertAdjacentHTML('beforeend','<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>');
        const menu=document.createElement('div');menu.id=id+'Menu';menu.className='fuel-picker-menu';menu.setAttribute('role','listbox');menu.hidden=true;
        const popover=typeof menu.showPopover==='function';
        if(popover)menu.setAttribute('popover','manual');
        wrapper.append(trigger,menu);
        const associated=select.labels?.[0];
        const name=label||select.getAttribute('aria-label')||associated?.textContent?.trim()||'Choisir une option';
        if(associated)associated.htmlFor=trigger.id;
        trigger.setAttribute('aria-label',name);
        trigger.setAttribute('aria-controls',menu.id);
        trigger.setAttribute('aria-describedby',text.id);
        menu.setAttribute('aria-label',name);
        let options=[],selectedIndex=0,typed='',typedTimer;
        function place(){
            if(menu.hidden||!popover)return;
            const r=trigger.getBoundingClientRect(), viewport=window.visualViewport;
            const top=viewport?.offsetTop||0,bottom=top+(viewport?.height||innerHeight);
            const above=Math.max(0,r.top-top-14),below=Math.max(0,bottom-r.bottom-14);
            const upwards=below<options.length*44+12&&above>below;
            menu.classList.toggle('opens-above',upwards);
            menu.style.left=r.left+'px';menu.style.width=r.width+'px';
            menu.style.maxHeight=Math.max(44,Math.min(320,upwards?above:below))+'px';
            menu.style.top=upwards?'auto':(r.bottom+6)+'px';
            menu.style.bottom=upwards?(innerHeight-r.top+6)+'px':'auto';
        }
        function highlight(index){
            if(!options.length)return;
            selectedIndex=(index+options.length)%options.length;
            for(let i=0;i<menu.children.length;i++)menu.children[i].classList.toggle('is-active',i===selectedIndex);
            const current=menu.children[selectedIndex];trigger.setAttribute('aria-activedescendant',current.id);
            const delta=current.offsetTop-menu.scrollTop;
            if(delta<0)menu.scrollTop=current.offsetTop;
            else if(delta+current.offsetHeight>menu.clientHeight)menu.scrollTop=current.offsetTop+current.offsetHeight-menu.clientHeight;
        }
        function close(){
            if(menu.hidden)return;
            if(popover&&menu.matches(':popover-open'))menu.hidePopover();
            menu.hidden=true;trigger.setAttribute('aria-expanded','false');trigger.removeAttribute('aria-activedescendant');
            clearTimeout(typedTimer);typed='';if(active===api)active=null;
        }
        function open(){
            if(!menu.hidden||trigger.disabled||wrapper.hidden||!options.length)return;
            active?.close();active=api;
            menu.hidden=false;trigger.setAttribute('aria-expanded','true');
            if(popover)menu.showPopover();
            place();highlight(Math.max(0,select.selectedIndex));
        }
        function choose(index){
            if(!options[index]||options[index].disabled)return;
            select.selectedIndex=index;syncSelection();close();
            select.dispatchEvent(new Event('input',{bubbles:true}));
            select.dispatchEvent(new Event('change',{bubbles:true}));
            trigger.focus({preventScroll:true});
        }
        function syncSelection(){
            text.textContent=select.selectedOptions[0]?.textContent||'Choisir';
            [...menu.children].forEach((item,i)=>item.setAttribute('aria-selected',String(!!options[i]?.selected)));
        }
        function sync(){
            options=[...select.options];
            wrapper.hidden=select.hidden;trigger.disabled=select.disabled||options.length===0;
            if(wrapper.hidden||trigger.disabled)close();
            if(menu.children.length!==options.length||options.some((option,i)=>menu.children[i]?.textContent!==option.textContent||menu.children[i]?.dataset.disabled!==String(option.disabled))){
                menu.replaceChildren();
                options.forEach((option,i)=>{
                    const item=document.createElement('button');item.type='button';item.id=id+'-option-'+i;item.className='fuel-picker-option';
                    item.tabIndex=-1;item.setAttribute('role','option');item.setAttribute('aria-disabled',String(option.disabled));item.dataset.disabled=String(option.disabled);
                    item.textContent=option.textContent;
                    item.addEventListener('pointerdown',e=>{if(e.pointerType==='mouse')e.preventDefault();});
                    item.addEventListener('click',()=>choose(i));
                    menu.append(item);
                });
            }
            syncSelection();if(!menu.hidden){place();highlight(Math.max(0,select.selectedIndex));}
        }
        function focus(){trigger.focus();}
        const api={close,place,sync,focus,wrapper};
        instances.set(select,api);
        new MutationObserver(sync).observe(select,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','disabled','selected','label','value']});
        select.addEventListener('input',syncSelection);select.addEventListener('change',syncSelection);
        trigger.addEventListener('click',()=>menu.hidden?open():close());
        wrapper.addEventListener('keydown',e=>{
            if(e.key==='Tab'){close();return;}
            if(e.key==='Escape'&&!menu.hidden){e.preventDefault();e.stopPropagation();close();trigger.focus({preventScroll:true});return;}
            if(['ArrowDown','ArrowUp','Home','End','Enter',' '].includes(e.key)){
                e.preventDefault();e.stopPropagation();
                if(menu.hidden){open();return;}
                if(e.key==='Enter'||e.key===' '){choose(selectedIndex);return;}
                highlight(e.key==='Home'?0:e.key==='End'?options.length-1:selectedIndex+(e.key==='ArrowDown'?1:-1));return;
            }
            if(e.key.length===1&&!e.ctrlKey&&!e.metaKey&&!e.altKey){
                e.preventDefault();if(menu.hidden)open();
                clearTimeout(typedTimer);typed+=e.key.toLocaleLowerCase('fr');typedTimer=setTimeout(()=>typed='',600);
                const found=options.findIndex(option=>option.textContent.toLocaleLowerCase('fr').startsWith(typed));
                if(found>=0)highlight(found);
            }
        });
        wrapper.addEventListener('focusout',e=>{if(!wrapper.contains(e.relatedTarget))close();});
        sync();return api;
    }
    function reposition(){
        if(!active)return;
        if(!active.wrapper.isConnected||active.wrapper.closest('dialog:not([open])')||active.wrapper.closest('details:not([open])')){active.close();return;}
        active.place();
    }
    document.addEventListener('pointerdown',e=>{if(active&&!active.wrapper.contains(e.target))active.close();});
    document.addEventListener('close',()=>active?.close(),true);
    document.addEventListener('scroll',e=>{if(!e.target?.closest?.('.fuel-picker-menu'))reposition();},true);
    window.addEventListener('resize',reposition);window.visualViewport?.addEventListener('resize',reposition);window.visualViewport?.addEventListener('scroll',reposition);
    window.FuelPicker={enhance,sync:select=>instances.get(select)?.sync(),focus:select=>instances.get(select)?.focus()};
})();
