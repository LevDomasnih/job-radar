/* Local, bounded location controls. No form state is persisted in the browser. */
(() => {
  const initialized = new WeakSet();
  let notify = () => {};
  function emit(input) {
    input.dispatchEvent(new Event('input', {bubbles:true}));
    input.dispatchEvent(new Event('change', {bubbles:true}));
  }
  window.initializeDestinationLocations = onEdit => {
    notify = onEdit;
    document.querySelectorAll('[data-location-editor]').forEach(editor => {
      if (initialized.has(editor)) return;
      initialized.add(editor);
      const form = editor.closest('form');
      const countries = Object.entries(JSON.parse(editor.querySelector('[data-location-countries]').textContent)).sort((a,b) => a[1].localeCompare(b[1], 'en'));
      const codeOf = value => countries.find(([code,name]) => code.toLowerCase()===value.trim().toLowerCase() || name.toLowerCase()===value.trim().toLowerCase())?.[0];
      const nameOf = code => countries.find(([key]) => key===code)?.[1];
      const rows = editor.querySelector('[data-destination-rows]');
      const sponsors = editor.querySelector('[data-sponsorship-rows]');
      const sponsorBank = new Map([...sponsors.children].map(row => [row.dataset.countrySponsorship, row]));
      const chipField = editor.querySelector('[data-excluded-countries]');
      const chips = chipField.querySelector('[data-country-chips]');
      function addChip(code) {
        if ([...chips.querySelectorAll('input')].some(input => input.value===code)) return;
        if (chips.children.length>=50) return;
        const label=document.createElement('label');label.className='country-chip';
        const input=document.createElement('input');input.type='checkbox';input.name='remote_excluded_country';input.value=code;input.checked=true;input.setAttribute('aria-label','Remove '+nameOf(code)+' from excluded countries');
        const name=document.createElement('span');name.textContent=nameOf(code);
        const remove=document.createElement('span');remove.textContent='×';remove.setAttribute('aria-hidden','true');
        label.append(input,name,remove);chips.append(label);
      }
      function syncSponsors() {
        const active=new Set([...rows.children].map(row => codeOf(row.querySelector('[data-country-picker]').value)).filter(Boolean));
        [...sponsors.children].forEach(row => {if (!active.has(row.dataset.countrySponsorship)) row.remove();});
        countries.filter(([code]) => active.has(code)).forEach(([code,name],i) => {
          if (!sponsorBank.has(code)) {
            const row=editor.querySelector('[data-sponsorship-template]').content.firstElementChild.cloneNode(true);
            row.dataset.countrySponsorship=code;row.querySelector('legend').textContent=name;
            row.querySelectorAll('input').forEach(input => {input.name='sponsor_'+code;input.checked=input.value==='unspecified';});
            sponsorBank.set(code,row);
          }
          const row=sponsorBank.get(code);
          if (sponsors.children[i]!==row) sponsors.insertBefore(row,sponsors.children[i]||null);
        });
        editor.querySelector('[data-sponsorship-empty]').hidden=active.size>0;
      }
      function update() {
        syncSponsors();
        const parts=[];
        [...rows.children].forEach(row => {
          const country=row.querySelector('[data-country-picker]').value.trim();
          const city=row.querySelector('[data-city-picker]').value.trim();
          const modes=[...row.querySelectorAll('.destination-modes input:checked')].map(input => input.name.endsWith('_remote')?'remote from here':input.name.endsWith('_hybrid')?'hybrid':'office');
          if (!country || !modes.length) return;
          const relocation=row.querySelector('[name$="_relocation"]:checked')?.value;
          const code=codeOf(country);
          const sponsorship=sponsors.querySelector(`[name="sponsor_${code}"]:checked`)?.value;
          parts.push([ [city,country].filter(Boolean).join(', ')+': '+modes.join(', '),
            relocation==='possible'?'willing to relocate':relocation==='no'?'no relocation':'relocation unconfirmed',
            sponsorship==='required'?'sponsorship required':sponsorship==='not_required'?'sponsorship not needed':'sponsorship unsure'].join(' · '));
        });
        editor.querySelector('[data-location-summary]').textContent=parts.length?parts.join('. ')+'.':'Choose at least one destination and work mode.';
        editor.querySelector('[data-destination-add]').disabled=rows.children.length>=101;
      }
      function reindex() {
        [...rows.children].forEach((row,i) => {
          row.querySelectorAll('input').forEach(input => {input.name=input.name.replace(/dest_(?:\d+|__index__)_/,'dest_'+i+'_');});
          row.querySelectorAll('[data-location-picker]').forEach(picker => {
            const input=picker.querySelector('input');const list=picker.querySelector('[role="listbox"]');
            const kind=picker.dataset.locationPicker;
            input.id='destination-'+i+'-'+kind;list.id=input.id+'-options';input.setAttribute('aria-controls',list.id);input.removeAttribute('aria-activedescendant');
            picker.parentElement.querySelector('label').htmlFor=input.id;
          });
          row.querySelector('[data-destination-remove]').value='remove_destination:'+i;
        });
        form.elements.destination_count.value=rows.children.length;
      }
      function initializePickers() {
        editor.querySelectorAll('[data-location-picker]').forEach(picker => {
          if (initialized.has(picker)) return;
          initialized.add(picker);
          const input=picker.querySelector('input');const list=picker.querySelector('[role="listbox"]');
          const status=picker.querySelector('[data-picker-status]');
          const kind=picker.dataset.locationPicker;
          input.setAttribute('role','combobox');input.setAttribute('aria-autocomplete','list');input.setAttribute('aria-expanded','false');input.setAttribute('aria-controls',list.id);
          let values=[],index=-1,timer,controller;
          const close=(hideStatus=true) => {list.hidden=true;if(hideStatus)status.hidden=true;input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');controller?.abort();clearTimeout(timer);};
          function render(next,message='') {
            values=next.slice(0,8);index=-1;list.replaceChildren();
            status.textContent=values.length?'':message||'No matching countries';status.hidden=values.length>0;
            values.forEach((value,i) => {
              const option=document.createElement('div');option.setAttribute('role','option');option.setAttribute('aria-selected','false');option.id=list.id+'-'+i;option.textContent=value.label;
              option.addEventListener('pointerdown',event=>event.preventDefault());option.addEventListener('click',()=>choose(i));list.append(option);
            });
            list.classList.toggle('above',innerHeight-input.getBoundingClientRect().bottom<240 && input.getBoundingClientRect().top>240);
            list.hidden=!values.length;input.setAttribute('aria-expanded',String(values.length>0));
          }
          function choose(i) {
            const value=values[i];if (!value) return;
            if (kind==='countries') {addChip(value.code);input.value='';}
            else input.value=value.value;
            emit(input);close();notify(form);
          }
          function suggest() {
            clearTimeout(timer);controller?.abort();
            if (kind!=='city') {
              const term=input.value.trim().toLocaleLowerCase();
              const selected=new Set([...chips.querySelectorAll('input:checked')].map(item=>item.value));
              if (kind==='countries' && selected.size>=50) {render([],'Choose up to 50 countries. Remove one to add another.');return;}
              render(countries.filter(([code,name])=>(name.toLocaleLowerCase().includes(term)||code.toLowerCase()===term) && (kind!=='countries'||!selected.has(code))).map(([code,name])=>({code,label:name,value:name})));
              return;
            }
            const term=input.value.trim();const scope=picker.closest('[data-destination-row],[data-base-location]');
            const country=codeOf(scope.querySelector('[data-country-picker]').value);
            render([],!country?'Choose a country first':term.length<2?'Type at least two letters':'Searching cities…');
            if (!country || term.length<2 || term.length>80 || /[,;·<>]/.test(term)) return;
            timer=setTimeout(async()=>{
              controller=new AbortController();const active=controller;
              try {
                const response=await fetch('/locations/suggest?q='+encodeURIComponent(term),{signal:active.signal,credentials:'same-origin',cache:'no-store'});
                const body=await response.json();
                if (active.signal.aborted || !input.isConnected || document.activeElement!==input || input.value.trim()!==term || codeOf(scope.querySelector('[data-country-picker]').value)!==country) return;
                const suffix=' · '+nameOf(country);
                const results=Array.isArray(body.cities)?body.cities.filter(value=>typeof value==='string'&&value.endsWith(suffix)).map(label=>({label,value:label.slice(0,-suffix.length)})):[];
                render(results,'No suggestions. You can enter a city manually.');
              } catch (_) {if (!active.signal.aborted && input.isConnected && document.activeElement===input) render([],'Suggestions unavailable. Enter a city manually.');}
            },250);
          }
          input.addEventListener('input',suggest);input.addEventListener('focus',suggest);
          // A fast return must not close a new list. Retain inline guidance on
          // blur so the next control cannot move between pointerdown and click.
          input.addEventListener('blur',()=>setTimeout(()=>{if(document.activeElement!==input)close(false);},100));
          input.addEventListener('keydown',event=>{
            if (event.key==='Escape') {event.preventDefault();close();return;}
            if (event.key==='Enter') {event.preventDefault();if(!list.hidden && values.length)choose(index>=0?index:0);return;}
            if (!['ArrowDown','ArrowUp'].includes(event.key)) return;
            event.preventDefault();if (list.hidden) suggest();if (!values.length) return;
            index=index<0?(event.key==='ArrowDown'?0:values.length-1):(index+(event.key==='ArrowDown'?1:-1)+values.length)%values.length;
            [...list.querySelectorAll('[role="option"]')].forEach((option,i)=>option.setAttribute('aria-selected',String(i===index)));
            const option=list.querySelectorAll('[role="option"]')[index];input.setAttribute('aria-activedescendant',option.id);option.scrollIntoView({block:'nearest'});
          });
        });
      }
      editor.addEventListener('click',event=>{
        const add=event.target.closest('[data-destination-add]');const remove=event.target.closest('[data-destination-remove]');
        if (!add && !remove) return;
        event.preventDefault();
        if (add && rows.children.length<101) rows.append(editor.querySelector('[data-destination-template]').content.firstElementChild.cloneNode(true));
        if (remove) remove.closest('[data-destination-row]').remove();
        reindex();initializePickers();update();notify(form);
        if (add) rows.lastElementChild?.querySelector('input').focus();else editor.querySelector('[data-destination-add]').focus();
      });
      chips.addEventListener('change',event=>{
        if (event.target.matches('input[type="checkbox"]') && !event.target.checked) {event.target.closest('.country-chip').remove();chipField.querySelector('[data-location-picker] input').focus();notify(form);}
      });
      editor.addEventListener('input',update);editor.addEventListener('change',update);
      initializePickers();update();
    });
  };
})();
