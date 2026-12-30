/* Reusable select-only combobox. Native select retains its value and change
   semantics; dynamic options/hide/disabled state are mirrored automatically.
   Long geographic lists can opt into a searchable popup. */
(function(){
    'use strict';
    let sequence=0, active=null;
    const instances=new WeakMap();
    const normalize=value=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('fr').replace(/[-’']/g,' ').replace(/\s+/g,' ');
    function enhance(select, label, {searchable=false}={}){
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
        const menu=document.createElement('div');menu.id=id+'Menu';menu.className=searchable?'fuel-picker-results':'fuel-picker-menu';menu.setAttribute('role','listbox');
        const panel=searchable?document.createElement('div'):menu;
        panel.hidden=true;panel.classList.add('fuel-picker-menu');
        let search=null,empty=null;
        if(searchable){
            panel.classList.add('fuel-picker-search-panel');
            search=document.createElement('input');search.type='search';search.placeholder='Rechercher une zone';search.className='fuel-picker-search';
            search.setAttribute('aria-label','Rechercher une zone');search.setAttribute('aria-controls',menu.id);
            search.autocomplete='off';search.spellcheck=false;search.enterKeyHint='done';
            empty=document.createElement('p');empty.className='fuel-picker-empty';empty.textContent='Aucun résultat';empty.hidden=true;empty.setAttribute('role','status');
            panel.append(search,menu,empty);
        }
        const popover=typeof panel.showPopover==='function';
        if(popover)panel.setAttribute('popover','manual');
        wrapper.append(trigger,panel);
        const associated=select.labels?.[0];
        const name=label||select.getAttribute('aria-label')||associated?.textContent?.trim()||'Choisir une option';
        if(associated)associated.htmlFor=trigger.id;
        trigger.setAttribute('aria-label',name);
        trigger.setAttribute('aria-controls',menu.id);
        trigger.setAttribute('aria-describedby',text.id);
        menu.setAttribute('aria-label',name);
        let options=[],selectedIndex=0,typed='',typedTimer;
        function place(){
            if(panel.hidden||!popover)return;
            const r=trigger.getBoundingClientRect(), viewport=window.visualViewport;
            const top=viewport?.offsetTop||0,bottom=top+(viewport?.height||innerHeight);
            const left=viewport?.offsetLeft||0,right=left+(viewport?.width||innerWidth);
            const above=Math.max(0,r.top-top-14),below=Math.max(0,bottom-r.bottom-14);
            const desired=Math.min(320,options.length*44+12+(searchable?50:0));
            const upwards=below<desired&&above>below;
            panel.classList.toggle('opens-above',upwards);
            const width=Math.min(r.width,Math.max(44,right-left-14));
            panel.style.left=Math.min(Math.max(r.left,left+7),right-width-7)+'px';panel.style.width=width+'px';
            panel.style.maxHeight=Math.max(44,Math.min(320,upwards?above:below))+'px';
            panel.style.top=upwards?'auto':(r.bottom+6)+'px';
            panel.style.bottom=upwards?(innerHeight-r.top+6)+'px':'auto';
        }
        function visible(){
            return options.map((option,i)=>i).filter(i=>!options[i].disabled&&!menu.children[i].hidden);
        }
        function highlight(index){
            const available=visible();
            if(!available.length){
                selectedIndex=-1;
                trigger.removeAttribute('aria-activedescendant');search?.removeAttribute('aria-activedescendant');
                return;
            }
            selectedIndex=available.includes(index)?index:available[0];
            for(let i=0;i<menu.children.length;i++)menu.children[i].classList.toggle('is-active',i===selectedIndex);
            const current=menu.children[selectedIndex];trigger.setAttribute('aria-activedescendant',current.id);
            search?.setAttribute('aria-activedescendant',current.id);
            const delta=current.getBoundingClientRect().top-menu.getBoundingClientRect().top;
            if(delta<0)menu.scrollTop+=delta;
            else if(delta+current.offsetHeight>menu.clientHeight)menu.scrollTop+=delta+current.offsetHeight-menu.clientHeight;
        }
        function move(step){
            const available=visible(),index=available.indexOf(selectedIndex);
            if(available.length)highlight(available[(Math.max(0,index)+step+available.length)%available.length]);
        }
        function filter(){
            const query=normalize(search?.value.trim()||'');
            [...menu.children].forEach((item,i)=>{item.hidden=!!query&&!normalize(options[i].textContent).includes(query);});
            if(empty)empty.hidden=menu.children.length===0||[...menu.children].some(item=>!item.hidden);
            if(!panel.hidden){place();highlight(Math.max(0,select.selectedIndex));}
        }
        function close(){
            if(panel.hidden)return;
            if(popover&&panel.matches(':popover-open'))panel.hidePopover();
            panel.hidden=true;trigger.setAttribute('aria-expanded','false');trigger.removeAttribute('aria-activedescendant');search?.removeAttribute('aria-activedescendant');
            clearTimeout(typedTimer);typed='';if(active===api)active=null;
        }
        function open(){
            if(!panel.hidden||trigger.disabled||wrapper.hidden||!options.length)return;
            active?.close();active=api;
            panel.hidden=false;trigger.setAttribute('aria-expanded','true');
            if(popover)panel.showPopover();
            if(search)search.value='';
            filter();
            if(search)search.focus({preventScroll:true});
        }
        function choose(index){
            if(!options[index]||options[index].disabled||menu.children[index].hidden)return;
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
            syncSelection();filter();
        }
        function focus(){trigger.focus();}
        const api={close,place,sync,focus,wrapper};
        instances.set(select,api);
        new MutationObserver(sync).observe(select,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','disabled','selected','label','value']});
        select.addEventListener('input',syncSelection);select.addEventListener('change',syncSelection);
        trigger.addEventListener('click',()=>panel.hidden?open():close());
        search?.addEventListener('input',filter);
        wrapper.addEventListener('keydown',e=>{
            if(e.key==='Tab'){if(e.target===search)trigger.focus({preventScroll:true});close();return;}
            if(e.key==='Escape'&&!panel.hidden){e.preventDefault();e.stopPropagation();close();trigger.focus({preventScroll:true});return;}
            const inSearch=e.target===search;
            if(inSearch&&!['ArrowDown','ArrowUp','Enter'].includes(e.key))return;
            if(['ArrowDown','ArrowUp','Home','End','Enter',' '].includes(e.key)){
                e.preventDefault();e.stopPropagation();
                if(panel.hidden){open();return;}
                if(e.key==='Enter'||e.key===' '){choose(selectedIndex);return;}
                const available=visible();
                if(e.key==='Home'||e.key==='End')highlight(e.key==='Home'?available[0]:available.at(-1));
                else move(e.key==='ArrowDown'?1:-1);
                return;
            }
            if(e.key.length===1&&!e.ctrlKey&&!e.metaKey&&!e.altKey){
                e.preventDefault();if(panel.hidden)open();
                if(search){search.value+=e.key;filter();return;}
                clearTimeout(typedTimer);typed+=normalize(e.key);typedTimer=setTimeout(()=>typed='',600);
                const found=options.findIndex(option=>!option.disabled&&normalize(option.textContent).startsWith(typed));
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
