(() => {
    'use strict';
    const $ = id => document.getElementById(id);
    const dialog = $('teamDialog');
    let mutation = null, busy = false;
    async function request(url, body) {
        const response = await fetch(url, {
            method: body === undefined ? 'GET' : 'POST',
            cache: 'no-store', credentials: 'same-origin',
            headers: body === undefined ? {} : {'Content-Type': 'application/json'},
            body: body === undefined ? undefined : JSON.stringify(body)
        });
        if (!response.ok) {
            let error;
            try { error = await response.json(); } catch (_) {}
            throw new Error(typeof error?.detail === 'string' ? error.detail : 'Action momentanément indisponible.');
        }
        return response.json();
    }
    function button(label, fn, danger = false) {
        const btn = document.createElement('button');
        btn.type = 'button'; btn.className = 'button' + (danger ? ' team-danger' : '');
        btn.textContent = label; btn.onclick = fn;
        return btn;
    }
    function formatDate(value) {
        return value ? new Date(value).toLocaleDateString('fr-FR') : '—';
    }
    function render(accounts) {
        $('teamCount').textContent = accounts.filter(account => account.active).length + ' actif(s)';
        $('teamList').replaceChildren();
        if (!accounts.length) {
            const empty = document.createElement('p'); empty.className = 'empty-note';
            empty.textContent = 'Aucun modérateur. Créez un accès depuis le formulaire.';
            $('teamList').append(empty); return;
        }
        for (const account of accounts) {
            const row = document.createElement('article'); row.className = 'team-row';
            const details = document.createElement('div'), title = document.createElement('div');
            title.className = 'team-row-title';
            const name = document.createElement('strong'); name.textContent = account.username;
            const badge = document.createElement('span'); badge.className = 'status-chip';
            badge.dataset.state = account.active ? 'ok' : 'warn'; badge.textContent = account.active ? 'Actif' : 'Révoqué';
            title.append(name, badge); details.append(title);
            const date = document.createElement('p');
            date.textContent = 'Créé le ' + formatDate(account.created_at) + (account.revoked_at ? ' · Révoqué le ' + formatDate(account.revoked_at) : account.rotated_at ? ' · Mot de passe renouvelé le ' + formatDate(account.rotated_at) : '');
            details.append(date); row.append(details);
            if (account.active) {
                const controls = document.createElement('div'); controls.className = 'team-row-actions';
                controls.append(button('Renouveler le mot de passe', () => confirm(account, 'rotate')),
                    button('Révoquer', () => confirm(account, 'revoke'), true));
                row.append(controls);
            }
            $('teamList').append(row);
        }
    }
    async function load() {
        $('teamRefresh').disabled = true;
        $('teamList').setAttribute('aria-busy', 'true');
        try { render(await request('/api/admin/moderators')); $('teamStatus').textContent = ''; }
        catch (error) {
            $('teamStatus').textContent = error.message;
            $('teamList').replaceChildren();
        }
        finally { $('teamRefresh').disabled = false; $('teamList').setAttribute('aria-busy', 'false'); }
    }
    function prepare(title, message) {
        $('teamDialogTitle').textContent = title;
        $('teamDialogText').textContent = message;
        $('teamCredential').hidden = true; $('teamDialogActions').hidden = false;
        $('teamPassword').value = ''; $('teamCopyStatus').textContent = '';
        mutation = null;
    }
    function showCredential(account) {
        prepare('Accès de ' + account.username,
            'Copiez ce mot de passe maintenant. Il ne sera plus visible après la fermeture. Le modérateur se connectera sur /admin/reports avec son identifiant et ce mot de passe.');
        $('teamCredential').hidden = false; $('teamDialogActions').hidden = true;
        $('teamPassword').value = account.password;
        if (!dialog.open) dialog.showModal();
        $('teamCopy').focus();
    }
    function confirm(account, action) {
        prepare(action === 'revoke' ? 'Révoquer ' + account.username + ' ?' : 'Renouveler le mot de passe ?',
            action === 'revoke' ? 'Cet accès sera coupé immédiatement. Les décisions déjà réalisées restent dans l’historique.' :
                'L’ancien mot de passe cessera immédiatement de fonctionner. Un nouveau sera affiché une seule fois.');
        mutation = {account, action};
        $('teamConfirm').textContent = action === 'revoke' ? 'Révoquer l’accès' : 'Renouveler';
        $('teamConfirm').classList.toggle('team-danger', action === 'revoke');
        dialog.showModal(); $('teamCancel').focus();
    }
    $('teamForm').onsubmit = async event => {
        event.preventDefault();
        if (busy) return;
        const submit = event.target.querySelector('button[type=submit]');
        busy = true; submit.disabled = true;
        try {
            const account = await request('/api/admin/moderators', {username: $('moderatorName').value});
            $('moderatorName').value = ''; await load(); showCredential(account);
        } catch (error) { $('teamStatus').textContent = error.message; }
        finally { busy = false; submit.disabled = false; }
    };
    $('teamConfirm').onclick = async () => {
        if (!mutation || busy) return;
        const {account, action} = mutation;
        busy = true; $('teamConfirm').disabled = true; $('teamCancel').disabled = true; $('teamDialogClose').disabled = true;
        try {
            const result = await request('/api/admin/moderators/' + encodeURIComponent(account.id) + '/' + action, {});
            await load();
            if (action === 'rotate') showCredential(result); else dialog.close();
        } catch (error) { $('teamDialogText').textContent = error.message; }
        finally { busy = false; $('teamConfirm').disabled = false; $('teamCancel').disabled = false; $('teamDialogClose').disabled = false; }
    };
    $('teamCopy').onclick = async () => {
        try {
            await navigator.clipboard.writeText($('teamPassword').value);
            $('teamCopyStatus').textContent = 'Mot de passe copié.';
        } catch (_) {
            $('teamPassword').select();
            $('teamCopyStatus').textContent = 'Sélectionné : copiez manuellement.';
        }
    };
    $('teamCancel').onclick = $('teamDialogClose').onclick = () => { if (!busy) { $('teamPassword').value = ''; dialog.close(); } };
    dialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
    dialog.addEventListener('close', () => { $('teamPassword').value = ''; mutation = null; });
    $('teamRefresh').onclick = load;
    load();
})();
