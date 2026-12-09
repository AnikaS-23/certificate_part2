const $ = (selector, parent = document) => parent.querySelector(selector);
const $$ = (selector, parent = document) => [...parent.querySelectorAll(selector)];
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
}[character]));
let selectedType = 'bonafide';
let currentUser = null;
let executiveQueueFilter = 'pending';
let latestStudentRequests = [];
let showAllStudentRequests = false;
const requests = [
  {name:'Meera Nair', initials:'MN', usn:'1RV22CS022', certificate:'Bonafide Certificate', purpose:'Scholarship application', submitted:'Today, 09:42', status:'Pending'},
  {name:'Kunal Mehta', initials:'KM', usn:'1RV22CS067', certificate:'Internship Permission', purpose:'Product Design Intern · Fluxroom', submitted:'Yesterday, 16:10', status:'Pending'},
  {name:'Sara Iqbal', initials:'SI', usn:'1RV22CS081', certificate:'Bonafide Certificate', purpose:'Passport / visa', submitted:'20 Nov, 12:15', status:'Pending'}
];
function showToast(message){ const toast=$('#toast'); toast.firstChild.textContent=message+' '; toast.classList.add('show'); setTimeout(()=>toast.classList.remove('show'),3200); }
function statusTone(status){if(status==='approved'||status==='issued')return'green';if(status==='rejected')return'red';if(status==='principal_review'||status==='forwarded')return'blue';return'amber';}
function renderQueue(items=requests){ $('#queue-list').innerHTML=items.map((r,i)=>`<article class="queue-item ${i===0?'selected':''}" data-index="${requests.indexOf(r)}"><div class="queue-avatar">${r.initials}</div><div><b>${r.name}</b><small>${r.certificate} · ${r.purpose}</small></div><div class="queue-meta"><span class="queue-status status ${statusTone(r.status.toLowerCase())}">${r.status}</span><time class="queue-date">${r.submitted}</time></div></article>`).join(''); $$('.queue-item').forEach(item=>item.addEventListener('click',()=>inspectRequest(Number(item.dataset.index)))); }
function inspectRequest(index){ const r=requests[index]; $$('.queue-item').forEach(el=>el.classList.toggle('selected',Number(el.dataset.index)===index)); $('#inspection').innerHTML=`<div class="inspect-head"><div><p class="eyebrow">Request ${index+1} of ${requests.length}</p><h3>${r.name}</h3><span class="status ${statusTone(r.status.toLowerCase())}"><i></i>${r.status}</span></div><button class="row-button" id="verify-certificate" aria-label="Verify certificate">⌁</button></div><div class="inspect-fields"><div><span>University seat number</span><b>${r.usn}</b></div><div><span>Programme</span><b>B.E. Computer Science</b></div><div><span>Certificate</span><b>${r.certificate}</b></div><div><span>Request purpose</span><b>${r.purpose}</b></div></div><div class="decision-actions"><button class="secondary reject" id="reject-request">Reject</button><button class="primary" id="approve-request">Forward to Principal <span>→</span></button></div>`;
  $('#approve-request').addEventListener('click',()=>{r.status='Forwarded'; showToast(`${r.name}'s request forwarded to Principal`); renderQueue(requests); $('#inspection').innerHTML='<div class="inspect-empty"><span>✓</span><h3>Request forwarded</h3><p>The Principal has been notified for final approval.</p></div>';});
  $('#reject-request').addEventListener('click',()=>{r.status='Rejected'; showToast('Rejection note requested'); $('.decision-actions').insertAdjacentHTML('afterend','<p class="rejection-note">A rejection reason is required before sending this decision.</p>');});
  $('#verify-certificate').addEventListener('click',()=>$('#verify-dialog').showModal());
}
function applyDashboardRole(user) {
  const executive = user.role !== 'student';
  const principal = user.role === 'principal';
  const hod = user.role === 'hod';
  const office = user.role === 'office';
  $('#student-view').classList.toggle('hidden', executive);
  $('#executive-view').classList.toggle('hidden', !executive);
  $('#executive-view').classList.toggle('principal-dashboard', principal || office);
  $('#context-label').textContent = principal ? 'Principal desk' : office ? 'Office desk' : hod ? 'HOD desk' : 'Student desk';
  $('#queue-eyebrow').textContent = principal
    ? 'Principal queue'
    : office
      ? 'Office queue'
      : 'Department queue';
  $('#page-title').innerHTML = principal
    ? 'Institutional approval<br><em>desk.</em>'
    : office
      ? 'Office approval<br><em>desk.</em>'
    : hod
      ? 'Department review<br><em>desk.</em>'
      : 'Your documents,<br><em>on their way.</em>';
  $('#intro-copy').textContent = principal
    ? 'Review requests forwarded by the department and record the institution’s final decision.'
    : office
      ? 'Review internship permission requests forwarded by the department.'
    : hod
      ? 'Review student applications, then move each request to its next responsible authority.'
      : 'Request official letters without visiting an administrative counter.';
  $('#request-trigger').classList.toggle('hidden', executive);
  $('#history-filter').textContent = hod ? 'Request history →' : 'Completed requests →';
  $$('#executive-view .metric').forEach(metric=>{
    const filter=principal
      ? metric.dataset.principalFilter||metric.dataset.filter
      : office
        ? metric.dataset.officeFilter||metric.dataset.filter
        : metric.dataset.hodFilter||metric.dataset.filter;
    metric.dataset.filter=filter;
    const label=principal
      ? metric.dataset.principalLabel
      : office
        ? metric.dataset.officeLabel
        : metric.dataset.hodLabel;
    if(label) $('.metric-label',metric).textContent=label;
  });
}
function updateDateLine() {
  $('#date-line').textContent = new Intl.DateTimeFormat('en-IN', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric'
  }).format(new Date());
}
updateDateLine();
setInterval(updateDateLine, 60000);
$$('.type-card').forEach(card=>card.addEventListener('click',()=>{selectedType=card.dataset.type;$$('.type-card').forEach(c=>c.classList.toggle('selected',c===card));}));
function openRequest(){
  const internship=selectedType==='internship';
  $('#request-form').reset();
  $('#dialog-title').textContent=internship?'Internship Permission':'Bonafide Certificate';
  $('#dialog-copy').textContent='Your identity is attached from your institutional profile. Tell us why you need the document and where it will be used.';
  $('#request-student-name').value=currentUser?.full_name||'';
  $('#request-student-usn').value=currentUser?.login_id||'';
  $('#request-student-email').value=currentUser?.email||'';
  $('#dynamic-fields').innerHTML=internship
    ? `<div class="form-grid">
        <label>Company / organisation<input id="request-company" required maxlength="200" placeholder="Organisation name"></label>
        <label>Role / domain<input id="request-domain-role" required maxlength="200" placeholder="Role or domain"></label>
        <label>Start date<input id="request-start-date" type="date" required></label>
        <label>End date<input id="request-end-date" type="date" required></label>
      </div>
      <label>Purpose / where will the letter be used?
        <input id="request-purpose" required maxlength="300" placeholder="e.g. Submit to the internship organisation">
      </label>`
    : `<label>Purpose / where will the certificate be used?
        <select id="request-purpose" required>
          <option value="Scholarship">Scholarship</option>
          <option value="Bank account / loan">Bank account / loan</option>
          <option value="Passport / visa">Passport / visa</option>
          <option value="Travel concession">Travel concession</option>
          <option value="Other official purpose">Other official purpose</option>
        </select>
      </label>`;
  $('#request-dialog').showModal();
}
$('#request-trigger').addEventListener('click',openRequest);$('#start-request').addEventListener('click',openRequest);$$('[data-close]').forEach(b=>b.addEventListener('click',()=>b.closest('dialog').close()));
function applyExecutiveFilter(filter){
  executiveQueueFilter=filter;
  $$('.metric').forEach(metric=>metric.classList.toggle('active',metric.dataset.filter===filter));
  const title={
    pending:'Requests awaiting review',
    accepted:'Accepted / forwarded requests',
    total:currentUser?.role==='principal'
      ? 'Requests received by the Principal'
      : currentUser?.role==='office'
        ? 'Requests received by the Office'
        : 'All department requests',
    approved:'Issued requests',
    rejected:'Rejected requests',
    completed:'Completed requests',
    history:'Request history'
  }[filter];
  if(title) $('#queue-title').textContent=title;
  if(currentUser) refreshLiveData(currentUser,{silent:true});
  else renderQueue(filter==='accepted'?requests.filter(r=>r.status==='Forwarded'):requests);
}
$$('.metric').forEach(metric=>metric.addEventListener('click',()=>applyExecutiveFilter(metric.dataset.filter)));
$('#history-filter').addEventListener('click', () => {
  applyExecutiveFilter(currentUser?.role === 'hod' ? 'history' : 'completed');
});
$('.details-button').addEventListener('click',()=>{
  if (latestStudentRequests.length) showStudentRequestDetails(latestStudentRequests[0]);
});
/* Full-stack API bridge: preserves the dashboard choreography while using the FastAPI state machine. */
const API_BASE = '';
const api = async (path, options = {}) => {
  const token = localStorage.getItem('certiflow_token');
  const isFormData = options.body instanceof FormData;
  const headers = {
    ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {})
  };
  if (isFormData) delete headers['Content-Type'];
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map(item => item.msg).join('; ')
      : data.detail;
    throw new Error(detail || 'Something went wrong');
  }
  return data;
};
const loginDialog = $('#login-dialog');
const loginError = $('#login-error');
let dashboardRefreshTimer = null;
let dashboardRefreshInProgress = null;
let dashboardRefreshPending = null;
let lastDashboardError = null;
$('#see-more-requests').addEventListener('click', () => {
  showAllStudentRequests = !showAllStudentRequests;
  const button = $('#see-more-requests');
  button.innerHTML = showAllStudentRequests
    ? 'Show latest five <span>↑</span>'
    : 'See more requests <span>↓</span>';
  $$('#requests-table-body [data-request-row]').forEach((row, index) => {
    row.classList.toggle('hidden', index >= 5 && !showAllStudentRequests);
  });
});
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible' && currentUser) {
    refreshLiveData(currentUser, { silent: true });
  }
});
function roleLabel(role) {
  return ({ hod: 'HOD', principal: 'Principal', office: 'Office', student: 'Student' })[role] || role || 'System';
}
function renderLatestStudentRequest(request) {
  const statusElement = $('#latest-request-status');
  const timeline = $('#latest-request-timeline');
  const detailsButton = $('.details-button');
  timeline.classList.remove('is-rejected');
  detailsButton.classList.toggle('hidden', !request);
  if (!request) {
    $('#latest-request-title').textContent = 'No certificate requests';
    $('#latest-request-id').textContent = 'Submit a request to see its progress here.';
    statusElement.textContent = 'No requests';
    statusElement.className = 'chip amber';
    timeline.replaceChildren();
    return;
  }

  const statusLabels = {
    hod_review: 'HOD review',
    principal_review: 'Principal review',
    office_review: 'Office review',
    approved: 'Issued',
    rejected: 'Rejected'
  };
  const title = request.cert_type === 'bonafide' ? 'Bonafide Certificate' : 'Internship Permission';
  const status = request.status;
  $('#latest-request-title').textContent = title;
  $('#latest-request-id').textContent = `${request.id} · Submitted ${new Date(request.created_at).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}`;
  statusElement.textContent = statusLabels[status] || status.replaceAll('_', ' ');
  statusElement.className = `chip ${statusTone(status)}`;

  if (status === 'rejected') {
    const rejectionEvent = [...(request.history || [])].reverse().find(item => item.action === 'reject');
    const rejectedBy = rejectionEvent ? roleLabel(rejectionEvent.actor_role) : 'Reviewer';
    timeline.classList.add('is-rejected');
    timeline.innerHTML = `
      <div class="latest-rejection">
        <b>Request rejected by ${escapeHtml(rejectedBy)}</b>
        <p>${escapeHtml(request.rejection_reason || rejectionEvent?.note || 'No reason was provided.')}</p>
      </div>`;
    return;
  }

  const timelineLabels = { approved: 'Issued' };
  timeline.innerHTML = (request.timeline || []).map(step => {
    const current = step.key === status;
    const detail = step.key === 'submitted'
      ? new Date(request.created_at).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
      : current
        ? status === 'approved' ? 'PDF and QR verification' : 'In progress'
        : step.complete ? 'Completed' : 'Waiting for previous review';
    return `<div class="step ${step.complete ? 'done' : current ? 'current' : ''}">
      <span>${step.complete ? '✓' : ''}</span>
      <div><b>${escapeHtml(timelineLabels[step.key] || step.label)}</b><small>${escapeHtml(detail)}</small></div>
    </div>`;
  }).join('');
}
function showStudentRequestDetails(request) {
  const history = request.history || [];
  const title = request.cert_type === 'bonafide' ? 'Bonafide Certificate' : 'Internship Permission';
  const rejectionEvent = [...history].reverse().find(item => item.action === 'reject');
  const rejectedBy = rejectionEvent
    ? roleLabel(rejectionEvent.actor_role)
    : request.principal_id ? 'Principal'
      : request.office_id ? 'Office'
        : request.hod_id ? 'HOD' : 'Reviewer';
  const historyLabels = {
    submitted: 'Application submitted',
    accept: 'HOD accepted and forwarded',
    forward: `HOD forwarded to ${request.cert_type === 'bonafide' ? 'Principal' : 'Office'}`,
    final_approve: `${request.cert_type === 'bonafide' ? 'Principal' : 'Office'} approved and issued`,
    revoked: 'Certificate revoked',
    document_uploaded: 'Supporting document uploaded'
  };
  $('#student-request-content').innerHTML = `
    <p class="eyebrow">${escapeHtml(request.id)}</p>
    <h2>${escapeHtml(title)}</h2>
    <div class="inspect-fields">
      <div><span>Request date</span><b>${escapeHtml(new Date(request.created_at).toLocaleString())}</b></div>
      <div><span>Current status</span><b>${escapeHtml(request.status.replaceAll('_', ' '))}</b></div>
    </div>
    ${request.rejection_reason ? `
      <section class="inspect-section">
        <h4>Rejection reason</h4>
        <div class="inspect-copy"><span>Rejected by ${escapeHtml(rejectedBy)}</span><p>${escapeHtml(request.rejection_reason)}</p></div>
      </section>` : ''}
    <section class="inspect-section">
      <h4>Request history</h4>
      ${history.length ? `<ol class="approval-history">${history.map(item => `
        <li>
          <b>${escapeHtml(item.action === 'reject' ? `Rejected by ${roleLabel(item.actor_role)}` : historyLabels[item.action] || item.action.replaceAll('_', ' '))}</b>
          <span>${escapeHtml(item.actor_name || 'System')}${item.actor_role ? ` · ${escapeHtml(roleLabel(item.actor_role))}` : ''}</span>
          ${item.note ? `<p>${escapeHtml(item.note)}</p>` : ''}
          <time>${escapeHtml(new Date(item.created_at).toLocaleString())}</time>
        </li>`).join('')}</ol>` : '<p class="inspect-muted">No request history has been recorded.</p>'}
    </section>`;
  $('#student-request-dialog').showModal();
}
function loginProblem(message) { loginError.textContent = message; loginError.classList.remove('hidden'); }
function resetOtpScreen(clearCredentials = false) {
  $('#otp-code').value = '';
  $('#otp-email-hint').textContent = '';
  $('#dev-otp').textContent = '';
  $('#otp-start-form').classList.remove('hidden');
  $('#otp-verify-form').classList.add('hidden');
  loginError.classList.add('hidden');
  if (clearCredentials) {
    $('#login-id').value = '';
    $('#login-email').value = '';
    $('#login-id-label').firstChild.textContent = 'USN or assigned login ID';
    $('#login-id').placeholder = 'Enter your assigned login ID';
  }
}
function setLoggedIn(user) {
  currentUser = user;
  executiveQueueFilter = 'pending';
  showAllStudentRequests = false;
  lastDashboardError = null;
  $('#login-dialog').close();
  $('.profile b').textContent = user.full_name;
  $('.profile span').textContent = user.role === 'student'
    ? `${user.login_id} · ${user.department || user.programme || 'Student'}`
    : user.designation;
  $('#student-context').textContent = user.role === 'student'
    ? `${user.login_id} · ${user.department || user.programme || 'Department not assigned'}`
    : '';
  $('.avatar').textContent = user.full_name.split(' ').map(n => n[0]).slice(0, 2).join('');
  applyDashboardRole(user);
  refreshLiveData(user);
  if (dashboardRefreshTimer) clearInterval(dashboardRefreshTimer);
  const sessionToken = localStorage.getItem('certiflow_token');
  const refreshTimer = setInterval(() => {
    if (!sessionToken || localStorage.getItem('certiflow_token') !== sessionToken) {
      clearInterval(refreshTimer);
      if (dashboardRefreshTimer === refreshTimer) dashboardRefreshTimer = null;
      return;
    }

    if (document.visibilityState === 'visible') {
      refreshLiveData(user, { silent: true });
    }
  }, 30000);
  dashboardRefreshTimer = refreshTimer;
}

async function refreshLiveData(user, { silent = false } = {}) {
  const sessionToken = localStorage.getItem('certiflow_token');
  if (!sessionToken || !user) return;
  if (dashboardRefreshInProgress === sessionToken) {
    dashboardRefreshPending = sessionToken;
    return;
  }
  dashboardRefreshPending = null;
  dashboardRefreshInProgress = sessionToken;

  try {
    if (user.role === 'student') {
      const mine = await api('/api/requests/mine');
      if (localStorage.getItem('certiflow_token') !== sessionToken) return;
      latestStudentRequests = mine;
      renderLatestStudentRequest(mine[0] || null);

const tableBody = $('#requests-table-body');

if (tableBody) {
tableBody.innerHTML = mine.length
  ? mine.map((request, index) => {
        const cert = request.certificate;
        const issued = cert && cert.status === 'valid';

        const title = request.cert_type === 'bonafide'
          ? 'Bonafide Certificate'
          : 'Internship Permission';

        const status = request.status.replaceAll('_', ' ');

        return `
          <tr data-request-row class="${index >= 5 && !showAllStudentRequests ? 'hidden' : ''}">
            <td><span class="doc-icon">⌁</span><b>${title}</b></td>
            <td class="mono">${request.id}</td>
            <td>${new Date(request.created_at).toLocaleDateString('en-IN', {
              day: '2-digit',
              month: 'short',
              year: 'numeric'
            })}</td>
            <td>
              <span class="status ${issued ? 'green' : statusTone(request.status)}">
                  <i></i>${issued ? 'Issued' : status}
              </span>
            </td>
            <td>
              <button type="button" class="row-button" data-request-details="${escapeHtml(request.id)}">Details</button>
              ${issued
                ? `<button type="button" class="row-button preview-certificate"
                     data-preview-cert="${escapeHtml(cert.cert_id)}"
                     aria-label="View ${title} PDF">View PDF</button>
                   <button class="row-button issued"
                     data-download-cert="${escapeHtml(cert.cert_id)}"
                     aria-label="Download ${title}">↓</button>`
                : ''}
            </td>
          </tr>
        `;
      }).join('')
    : '<tr><td colspan="5">No requests submitted yet.</td></tr>';

  $('#see-more-requests').classList.toggle('hidden', mine.length <= 5);

  tableBody.onclick = async event => {
    const detailsButton = event.target.closest('[data-request-details]');
    if (detailsButton) {
      const request = latestStudentRequests.find(item => item.id === detailsButton.dataset.requestDetails);
      if (request) showStudentRequestDetails(request);
      return;
    }
    const previewButton = event.target.closest('[data-preview-cert]');
    if (previewButton) {
      previewCertificate(previewButton.dataset.previewCert);
      return;
    }
    const button = event.target.closest('[data-download-cert]');
    if (!button) return;

    const certId = button.dataset.downloadCert;

    try {
      const response = await fetch(
        `${API_BASE}/api/certificates/${encodeURIComponent(certId)}/download`,
        {
          headers: {
            Authorization: `Bearer ${localStorage.getItem('certiflow_token')}`
          }
        }
      );

      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || 'Download failed');
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');

      link.href = url;
      link.download = `${certId}.pdf`;
      link.click();

      URL.revokeObjectURL(url);
    } catch (error) {
      showToast(error.message);
    }
  };
}


      if (!mine.length) {
        $('.request-id').textContent = 'No requests submitted yet';
        $('.status-card h2').textContent = 'No certificate requests';
        const statusElement = $('.status-card .chip');
        if (statusElement) {
          statusElement.textContent = 'No requests';
          statusElement.className = 'chip amber';
        }
        const timeline = $('.status-card .timeline');
        if (timeline) timeline.replaceChildren();
        const actions = document.querySelector('#student-certificate-actions');
        if (actions) actions.remove();
        return;
      }

      const latest = mine[0];
      const cert = latest.certificate;

      $('.request-id').textContent =
        `${latest.id} · Submitted ${new Date(latest.created_at).toLocaleDateString()}`;

      $('.status-card h2').textContent =
        latest.cert_type === 'bonafide'
          ? 'Bonafide Certificate'
          : 'Internship Permission';

      const statusElement = $('.status-card .chip');

if (statusElement) {
  statusElement.textContent = latest.status.replaceAll('_', ' ');
  statusElement.className =
    `chip ${latest.status === 'approved' ? 'green' : 'amber'}`;
}

const timeline = $('.status-card .timeline');

if (timeline && latest.timeline) {
  timeline.innerHTML = latest.timeline.map((step, index) => {
    const done = step.complete;
    const current = !done &&
      latest.status !== 'approved' &&
      latest.status !== 'rejected' &&
      latest.timeline.findIndex(item => !item.complete) === index;

    return `
      <div class="step ${done ? 'done' : current ? 'current' : ''}">
        <span>${done ? '✓' : ''}</span>
        <div><b>${step.label}</b></div>
      </div>
    `;
  }).join('');
}

      const existing = document.querySelector('#student-certificate-actions');

      if (existing) existing.remove();

      if (cert && cert.status === 'valid') {
        const actions = document.createElement('div');
        actions.id = 'student-certificate-actions';

        actions.innerHTML = `
          <p>Certificate ID: <strong>${cert.cert_id}</strong></p>
          <button class="primary" id="download-certificate">
            Download Certificate PDF
          </button>
          <a href="/verify/${encodeURIComponent(cert.cert_id)}"
             target="_blank">
            Verify Certificate
          </a>
        `;

        $('.status-card').appendChild(actions);
        document.querySelector('#download-certificate')
  .addEventListener('click', async () => {
    try {
      const token = localStorage.getItem('certiflow_token');

      const response = await fetch(
        `${API_BASE}/api/certificates/${encodeURIComponent(cert.cert_id)}/download`,
        {
          headers: {
            Authorization: `Bearer ${token}`
          }
        }
      );

      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || 'Download failed');
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');

      link.href = url;
      link.download = `${cert.cert_id}.pdf`;
      link.click();

      URL.revokeObjectURL(url);
    } catch (error) {
      showToast(error.message);
    }
  });
      }

    } else {
      const queueFilter = executiveQueueFilter;
      const path = queueFilter === 'pending'
        ? '/api/executive/queue'
        : `/api/executive/queue?status=${encodeURIComponent(queueFilter)}`;
      const queue = await api(path);
      if (localStorage.getItem('certiflow_token') !== sessionToken) return;
      if (executiveQueueFilter !== queueFilter) return;

      const metricValues = {
        pending: queue.summary.pending,
        accepted: queue.summary.accepted,
        total: queue.summary.received ?? queue.summary.total,
        approved: queue.summary.approved ?? 0,
        rejected: queue.summary.rejected ?? 0
      };
      $$('#executive-view .metric').forEach(metric => {
        $('.metric-num', metric).textContent = metricValues[metric.dataset.filter] ?? 0;
      });

      $('#queue-list').innerHTML = queue.items.map((r, i) =>
        `<article class="queue-item ${i === 0 ? 'selected' : ''}"
          data-api-request="${escapeHtml(r.id)}">
          <div class="queue-avatar">
            ${escapeHtml(r.student.full_name.split(' ').map(n => n[0]).slice(0, 2).join(''))}
          </div>
          <div>
            <b>${escapeHtml(r.student.full_name)}</b>
            <small>${r.cert_type === 'bonafide' ? 'Bonafide Certificate' : 'Internship Permission'} · ${escapeHtml(r.purpose || r.company_name || 'Purpose not provided')}</small>
          </div>
          <div class="queue-meta">
            <span class="queue-status status ${statusTone(r.status)}">${escapeHtml(r.status.replaceAll('_', ' '))}</span>
            <time class="queue-date">${escapeHtml(new Date(r.created_at).toLocaleDateString())}</time>
            ${r.rejection_reason ? `<small class="queue-rejection">Rejection: ${escapeHtml(r.rejection_reason)}</small>` : ''}
          </div>
        </article>`
      ).join('') || '<p class="empty-queue">No requests in this queue.</p>';

      $$('.queue-item[data-api-request]').forEach(item =>
        item.addEventListener('click', () =>
          showApiInspection(
            queue.items.find(r => r.id === item.dataset.apiRequest),
            user
          )
        )
      );
    }
    lastDashboardError = null;
  } catch (error) {
    if (localStorage.getItem('certiflow_token') === sessionToken &&
        (!silent || lastDashboardError !== error.message)) {
      showToast(error.message);
    }
    lastDashboardError = error.message;
  } finally {
    if (dashboardRefreshInProgress === sessionToken) {
      dashboardRefreshInProgress = null;
      if (dashboardRefreshPending === sessionToken) {
        dashboardRefreshPending = null;
        refreshLiveData(user, { silent: true });
      }
    }
  }
}

  function formatFileSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  async function downloadRequestDocument(requestId, file) {
    try {
      const response = await fetch(
        `${API_BASE}/api/requests/${encodeURIComponent(requestId)}/documents/${encodeURIComponent(file.id)}`,
        { headers: { Authorization: `Bearer ${localStorage.getItem('certiflow_token')}` } }
      );
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || 'Document download failed');
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = file.original_name;
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      showToast(error.message);
    }
  }

  async function downloadIssuedCertificate(certificate) {
    try {
      const response = await fetch(
        `${API_BASE}/api/certificates/${encodeURIComponent(certificate.cert_id)}/download`,
        { headers: { Authorization: `Bearer ${localStorage.getItem('certiflow_token')}` } }
      );
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || 'Certificate download failed');
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `${certificate.cert_id}.pdf`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      showToast(error.message);
    }
  }

  async function openPdfPreview(path, errorMessage) {
    const previewWindow = window.open('about:blank', '_blank');
    if (!previewWindow) {
      showToast('Allow pop-ups to preview the certificate PDF.');
      return;
    }
    try {
      const response = await fetch(path, {
        headers: { Authorization: `Bearer ${localStorage.getItem('certiflow_token')}` }
      });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || errorMessage);
      }
      const url = URL.createObjectURL(await response.blob());
      previewWindow.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (error) {
      previewWindow.close();
      showToast(error.message);
    }
  }

  function previewCertificate(certId) {
    return openPdfPreview(
      `${API_BASE}/api/certificates/${encodeURIComponent(certId)}/download`,
      'Certificate preview failed'
    );
  }

  function previewRequestCertificate(requestId) {
    return openPdfPreview(
      `${API_BASE}/api/requests/${encodeURIComponent(requestId)}/preview`,
      'Draft preview failed'
    );
  }

  function showApiInspection(request, user) {
    if (!request) return;
    const title = request.cert_type === 'bonafide' ? 'Bonafide Certificate' : 'Internship Permission';
    const canReview = (user.role === 'hod' && request.status === 'hod_review') ||
      (user.role === 'principal' && request.cert_type === 'bonafide' && request.status === 'principal_review') ||
      (user.role === 'office' && request.cert_type === 'internship' && request.status === 'office_review');
    const submittedAt = new Date(request.created_at).toLocaleString();
    const documents = request.documents || [];
    const history = request.history || [];
    const certificate = request.certificate;
    const historyLabels = {
      submitted: 'Application submitted',
      accept: 'HOD accepted and forwarded',
      forward: `HOD forwarded to ${request.cert_type === 'bonafide' ? 'Principal' : 'Office'}`,
      final_approve: `${request.cert_type === 'bonafide' ? 'Principal' : 'Office'} approved and issued`,
      revoked: 'Certificate revoked',
      document_uploaded: 'Supporting document uploaded'
    };
    let actions = '';
    if (canReview) {
      actions = `<div class="decision-actions">
        <button class="secondary reject" data-api-action="reject">Reject</button>
        ${user.role === 'hod'
          ? `<button class="primary" data-api-action="accept">Forward to ${request.cert_type === 'bonafide' ? 'Principal' : 'Office'}</button>`
          : '<button class="primary" data-api-action="final_approve">Accept and Issue</button>'}
      </div>`;
    }
    const documentList = documents.length
      ? `<ul class="document-list">${documents.map(file => `
          <li><button type="button" class="document-download" data-document-id="${escapeHtml(file.id)}">
            ${escapeHtml(file.original_name)} <small>${formatFileSize(file.size_bytes)}</small>
          </button></li>`).join('')}</ul>`
      : '<p class="inspect-muted">No supporting documents uploaded.</p>';
    const certificateDetails = certificate
      ? `<section class="inspect-section">
          <h4>Issued certificate</h4>
          <div class="inspect-copy"><span>Certificate number</span><p>${escapeHtml(certificate.cert_id)}</p></div>
          <div class="inspect-copy"><span>Issue date</span><p>${escapeHtml(new Date(certificate.issued_at).toLocaleString())}</p></div>
          <div class="inspect-copy"><span>Approved by</span><p>${escapeHtml(certificate.signed_by || 'Not recorded')}</p></div>
          <div class="inspect-copy"><span>Certificate status</span><p>${escapeHtml(certificate.status)}</p></div>
          <button type="button" class="secondary" id="view-issued-certificate">View certificate PDF</button>
          <button type="button" class="secondary" id="download-issued-certificate">Download issued certificate PDF</button>
        </section>`
      : '';
    const draftPreview = !certificate && ['hod_review', 'principal_review', 'office_review'].includes(request.status)
      ? `<section class="inspect-section">
          <h4>Certificate preview</h4>
          <p class="inspect-muted">Watermarked draft. Certificate number, QR verification, integrity hash, and final approval records are added when issued.</p>
          <button type="button" class="secondary" id="preview-request-certificate">View draft PDF</button>
        </section>`
      : '';
    const historyList = history.length
      ? `<ol class="approval-history">${history.map(item => `
          <li>
            <b>${escapeHtml(item.action === 'reject' ? `Rejected by ${roleLabel(item.actor_role)}` : historyLabels[item.action] || item.action.replaceAll('_', ' '))}</b>
            <span>${escapeHtml(item.actor_name || 'System')}${item.actor_role ? ` · ${escapeHtml(roleLabel(item.actor_role))}` : ''}</span>
            ${item.note ? `<p>${escapeHtml(item.note)}</p>` : ''}
            <time>${escapeHtml(new Date(item.created_at).toLocaleString())}</time>
          </li>`).join('')}</ol>`
      : '<p class="inspect-muted">No approval activity has been recorded.</p>';
    const internshipDetails = request.cert_type === 'internship'
      ? `<div><span>Organisation</span><b>${escapeHtml(request.company_name || '—')}</b></div>
         <div><span>Role / domain</span><b>${escapeHtml(request.domain_role || '—')}</b></div>
         <div><span>Internship dates</span><b>${escapeHtml(request.start_date || '—')} – ${escapeHtml(request.end_date || '—')}</b></div>`
      : '';
    $('#inspection').innerHTML = `
      <div class="inspect-head">
        <div>
          <p class="eyebrow">${escapeHtml(request.id)} · Applied ${escapeHtml(submittedAt)}</p>
          <h3>${escapeHtml(request.student.full_name)}</h3>
          <span class="status ${statusTone(request.status)}"><i></i>${escapeHtml(request.status.replaceAll('_', ' '))}</span>
        </div>
      </div>
      <section class="inspect-section">
        <h4>Student and certificate</h4>
        <div class="inspect-fields">
          <div><span>USN</span><b>${escapeHtml(request.student.login_id)}</b></div>
          <div><span>Certificate type</span><b>${escapeHtml(title)}</b></div>
          <div><span>Department</span><b>${escapeHtml(request.student.department || '—')}</b></div>
          <div><span>Course</span><b>${escapeHtml(request.student.programme || '—')}</b></div>
          <div><span>Application date</span><b>${escapeHtml(submittedAt)}</b></div>
          ${request.mobile_number ? `<div><span>Contact number</span><b>${escapeHtml(request.mobile_number)}</b></div>` : ''}
          ${internshipDetails}
        </div>
      </section>
      <section class="inspect-section">
        <h4>Application details</h4>
        <div class="inspect-copy"><span>Reason for request</span><p>${escapeHtml(request.reason || 'Not provided')}</p></div>
        <div class="inspect-copy"><span>Purpose / where it will be used</span><p>${escapeHtml(request.purpose || 'Not provided')}</p></div>
        <div class="inspect-copy"><span>Additional information</span><p>${escapeHtml(request.additional_info || 'None provided')}</p></div>
      </section>
      <section class="inspect-section">
        <h4>Supporting documents</h4>
        ${documentList}
      </section>
      <section class="inspect-section">
        <h4>Approval status and history</h4>
        ${historyList}
      </section>
      ${draftPreview}
      ${certificateDetails}
      ${actions}`;
    $$('.document-download', $('#inspection')).forEach(button => {
      const file = documents.find(item => item.id === button.dataset.documentId);
      if (file) button.addEventListener('click', () => downloadRequestDocument(request.id, file));
    });
    const certificateDownload = $('#download-issued-certificate', $('#inspection'));
    if (certificateDownload) {
      certificateDownload.addEventListener('click', () => downloadIssuedCertificate(certificate));
    }
    const certificatePreview = $('#view-issued-certificate', $('#inspection'));
    if (certificatePreview) {
      certificatePreview.addEventListener('click', () => previewCertificate(certificate.cert_id));
    }
    const requestPreview = $('#preview-request-certificate', $('#inspection'));
    if (requestPreview) {
      requestPreview.addEventListener('click', () => previewRequestCertificate(request.id));
    }
    const recordDecision = async (action, reason, button) => {
      button.disabled = true;
      try {
        await api('/api/executive/decision', {
          method: 'POST',
          body: JSON.stringify({ request_id: request.id, action, reason })
        });
        const destination = request.cert_type === 'bonafide' ? 'Principal' : 'Office';
        showToast(action === 'final_approve'
          ? 'Certificate issued with verification hash'
          : action === 'accept' || action === 'forward'
            ? `Request forwarded to ${destination}`
            : 'Decision recorded');
        refreshLiveData(user);
        $('#inspection').innerHTML = '<div class="inspect-empty"><span>✓</span><h3>Decision recorded</h3><p>The request decision has been recorded. The student will be notified by email.</p></div>';
      } catch (error) {
        button.disabled = false;
        showToast(error.message);
      }
    };
    $$('.decision-actions button', $('#inspection')).forEach(button => button.addEventListener('click', () => {
      const action = button.dataset.apiAction;
      if (action !== 'reject') {
        recordDecision(action, null, button);
        return;
      }
      const decisionActions = button.closest('.decision-actions');
      decisionActions.innerHTML = `
        <form class="rejection-form">
          <label>Rejection Reason
            <textarea name="reason" required minlength="3" maxlength="500" rows="3" placeholder="Explain why this request is being rejected."></textarea>
          </label>
          <div class="rejection-form-actions">
            <button type="button" class="secondary" data-cancel-rejection>Cancel</button>
            <button type="submit" class="primary">Submit rejection</button>
          </div>
        </form>`;
      const form = $('form', decisionActions);
      const reasonField = $('textarea', form);
      reasonField.addEventListener('input', () => reasonField.setCustomValidity(''));
      $('[data-cancel-rejection]', form).addEventListener('click', () => showApiInspection(request, user));
      form.addEventListener('submit', event => {
        event.preventDefault();
        const reason = reasonField.value.trim();
        if (reason.length < 3) {
          reasonField.setCustomValidity('Enter a rejection reason of at least 3 characters.');
          reasonField.reportValidity();
          return;
        }
        recordDecision('reject', reason, $('button[type="submit"]', form));
      });
    }));
  }
$('#otp-start-form').addEventListener('submit', async event => {
  event.preventDefault();
  resetOtpScreen();

  try {
    const loginId = $('#login-id');
    const loginEmail = $('#login-email');
    if (!loginId || !loginEmail) {
      throw new Error('Login form fields are missing. Reload the page and try again.');
    }

    const result = await api('/api/auth/request-otp', {
      method: 'POST',
      body: JSON.stringify({
        login_id: loginId.value.trim(),
        email: loginEmail.value.trim()
      })
    });

    $('#otp-email-hint').textContent = result.email_hint;
    $('#dev-otp').textContent = result.dev_otp
      ? `Development code: ${result.dev_otp}`
      : '';

    $('#otp-start-form').classList.add('hidden');
    $('#otp-verify-form').classList.remove('hidden');
    $('#otp-code').focus();

    } catch (error) {
    loginProblem(error.message);
    }
  });
  
$('#otp-verify-form').addEventListener('submit', async event => {
  event.preventDefault();
  try {
    const loginId = $('#login-id');
    const code = $('#otp-code');
    if (!loginId || !code) {
      throw new Error('Verification form fields are missing. Reload the page and try again.');
    }

    const result = await api('/api/auth/verify-otp', {
      method: 'POST',
      body: JSON.stringify({
        login_id: loginId.value.trim(),
        code: code.value.trim()
      })
    });
    localStorage.setItem('certiflow_token', result.token);
    localStorage.setItem('certiflow_user', JSON.stringify(result.user));
    setLoggedIn(result.user);
  } catch (error) {
    loginProblem(error.message);
  }
});
$('#restart-login').addEventListener('click', () => resetOtpScreen());

$('#request-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (!currentUser) return;

  const isInternship = selectedType === 'internship';
  const formData = new FormData();
  const values = {
    cert_type: selectedType,
    purpose: $('#request-purpose').value.trim(),
    reason: $('#request-reason').value.trim(),
    additional_info: $('#request-additional-info').value.trim(),
    mobile_number: $('#request-mobile').value.trim()
  };
  if (isInternship) {
    values.company_name = $('#request-company').value.trim();
    values.domain_role = $('#request-domain-role').value.trim();
    values.start_date = $('#request-start-date').value;
    values.end_date = $('#request-end-date').value;
  }
  Object.entries(values).forEach(([key, value]) => formData.append(key, value));
  [...$('#request-documents').files].forEach(file => formData.append('documents', file));

  const submitButton = $('#request-form button[type="submit"]');
  submitButton.disabled = true;
  try {
    const result = await api('/api/requests', { method: 'POST', body: formData });
    $('#request-dialog').close();
    $('#request-form').reset();
    showToast(result.message);
    refreshLiveData(currentUser);
  } catch (error) {
    showToast(error.message);
  } finally {
    submitButton.disabled = false;
  }
});
(async () => { const stored = localStorage.getItem('certiflow_user'); const token = localStorage.getItem('certiflow_token'); if (stored && token) { try { setLoggedIn(await api('/api/me')); return; } catch { localStorage.removeItem('certiflow_token'); localStorage.removeItem('certiflow_user'); } } loginDialog.showModal(); })();
/* Logout */
document.getElementById('logout-button').addEventListener('click', () => {
  if (dashboardRefreshTimer) clearInterval(dashboardRefreshTimer);
  dashboardRefreshTimer = null;
  currentUser = null;
  latestStudentRequests = [];
  showAllStudentRequests = false;
  dashboardRefreshPending = null;
  lastDashboardError = null;
  localStorage.removeItem('certiflow_token');
  localStorage.removeItem('certiflow_user');

  document.querySelector('.profile b').textContent = 'Not logged in';
  document.querySelector('.profile span').textContent = '';
  document.querySelector('.avatar').textContent = '?';
  $('#student-context').textContent = '';
  $('#requests-table-body').innerHTML = '<tr><td colspan="5">No requests submitted yet.</td></tr>';
  $('#see-more-requests').classList.add('hidden');
  $('#see-more-requests').innerHTML = 'See more requests <span>↓</span>';
  renderLatestStudentRequest(null);
  const certificateActions = document.querySelector('#student-certificate-actions');
  if (certificateActions) certificateActions.remove();
  executiveQueueFilter = 'pending';
  $$('.metric').forEach(metric => metric.classList.toggle('active', metric.dataset.filter === 'pending'));
  $$('#executive-view .metric-num').forEach(metric => { metric.textContent = '0'; });
  $('#queue-title').textContent = 'Requests awaiting review';
  $('#queue-list').replaceChildren();
  $('#inspection').innerHTML = '<div class="inspect-empty"><span>↙</span><h3>Choose a request</h3><p>Student details and approval actions appear here.</p></div>';

  applyDashboardRole({ role: 'student' });

  resetOtpScreen(true);
  loginDialog.showModal();
});
