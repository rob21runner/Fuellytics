const API_BASE_URL = `${window.location.protocol}//${window.location.host}`;
function analyticsAllowed() { return window.FuelPrivacy?.analytics() === true; }
function getAnalyticsUserId() {
    if (!analyticsAllowed()) return null;
    try {
        let id=localStorage.getItem('userId');
        if(!id){
            id=crypto.randomUUID();localStorage.setItem('userId',id);
            fetch(`${API_BASE_URL}/track/`,{method:'POST',keepalive:true,referrerPolicy:'no-referrer',
                headers:{'Content-Type':'application/json'},body:JSON.stringify({userId:id,type:'new_user',page:analyticsPage()})}).catch(()=>{});
        }
        return id;
    } catch { return null; }
}
function sendAnalytics(type,page,data={}) {
    const userId=getAnalyticsUserId();if(!userId)return;
    fetch(`${API_BASE_URL}/track/`,{method:'POST',keepalive:true,referrerPolicy:'no-referrer',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({userId,type,page,data})}).catch(()=>{});
}
function analyticsPage() {
    return location.pathname.startsWith('/prix-carburant') ? 'city' : location.pathname;
}
window.addEventListener('fuel:privacy',event=>{if(event.detail.analytics)trackPageView(analyticsPage());});
let textColor = '#333'

function updateThemeColor() {
  const isDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  textColor = isDark ? '#f4f5f6' : '#333'
  const metaThemeColor = document.querySelector('meta[name="theme-color"]');
  if (metaThemeColor) {
    metaThemeColor.setAttribute('content', isDark ? '#333' : '#f4f5f6');
  }
}

updateThemeColor();

window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', updateThemeColor);


function trackPageView(page) {sendAnalytics('pageview',page);}
function trackEvent(type,data={}) {sendAnalytics(type,analyticsPage(),data);}
function trackLeave(page,durationMs) {sendAnalytics('leave',page,{durationMs});}
