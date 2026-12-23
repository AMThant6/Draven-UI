import { useCallback, useEffect, useState } from 'react';
import { useTheme } from '@/hooks/useTheme';
import { Alert, Button, ConfigProvider, Input, Layout, Modal, Spin, Tag, message } from 'antd';
import { CloudServerOutlined, ReloadOutlined, LockOutlined, SafetyCertificateOutlined, DatabaseOutlined, CloudDownloadOutlined, GlobalOutlined } from '@ant-design/icons';
import { HttpUtil } from '@/utils';
import AppSidebar from '@/layouts/AppSidebar';
import './DravenPage.css';

type Job = { state: string; action: string; message: string; updated: string };
type State = {
  managed: boolean; version?: string; domain?: string; certificate?: string;
  firewall?: string; panel?: string; subscription?: string; job?: Job;
  rules?: string[]; staged?: string; backups?: string[]; automaticFirewall?: boolean;
};
const endpoint = '/panel/api/draven';

export default function DravenPage() {
  const { antdThemeConfig, isDark, isUltra } = useTheme();
  const [data, setData] = useState<State | null>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [domain, setDomain] = useState('');
  const [email, setEmail] = useState('');
  const [token, setToken] = useState('');
  const [zone, setZone] = useState('');
  const [ipv4, setIPv4] = useState('');
  const [confirm, setConfirm] = useState('');
  const [messages, context] = message.useMessage();
  const refresh = useCallback(async () => {
    const r = await HttpUtil.get<State>(endpoint + '/status', undefined, { silent: true, timeout: 10000 });
    if (r.success && r.obj) { setData(r.obj); setError(''); }
    else setError('Unable to contact the host manager. If the panel is restarting, try again shortly.');
  }, []);
  useEffect(() => { void refresh(); const id = window.setInterval(() => { if (!document.hidden) void refresh(); }, 5000); return () => window.clearInterval(id); }, [refresh]);
  const busy = pending || data?.job?.state === 'running' || data?.job?.state === 'queued';
  const submit = async (action: string) => {
    setConfirm(''); setPending(true);
    const fields = action === 'domain' ? { domain: domain.trim().toLowerCase(), email: email.trim(), token, zone: zone.trim(), ipv4: ipv4.trim() } : {};
    const r = await HttpUtil.post(endpoint + '/job', { action, ...fields }, { headers: { 'Content-Type': 'application/json' }, silent: true });
    setToken('');
    if (r.success) { messages.success('Operation queued. Check the operation log.'); await refresh(); }
    else messages.error(r.msg || 'Operation was not queued');
    setPending(false);
  };
  const cert = data?.certificate || 'Bootstrap certificate';
  const validForm = /^[a-z0-9.-]+\.[a-z]{2,}$/i.test(domain.trim()) && email.includes('@') && token.length > 10 && (!zone || !!ipv4) && (!ipv4 || !!zone);
  return <ConfigProvider theme={antdThemeConfig}>
    {context}
    <Layout className={`draven-page ${isDark ? "is-dark" : ""} ${isUltra ? "is-ultra" : ""}`}><AppSidebar/><Layout className="content-shell"><Layout.Content className="content-area"><div className="draven-console">
      <header className="draven-head"><div><div className="draven-brand">DRAVEN / CONTROL PLANE</div><h1>Server management</h1><p>Domain, TLS, firewall and releases in one place.</p></div><Button icon={<ReloadOutlined />} onClick={refresh}>Refresh</Button></header>
      {error && <Alert showIcon type="warning" message={error} />}
      {!data ? <Spin/> : !data.managed ? <Alert showIcon type="info" message="Managed installation required" description="Install Draven-UI using the release installer on a supported Ubuntu or Debian server. Host operations are unavailable in development mode." /> :
      <>
        <div className="draven-metrics">
          {[['Panel',data.panel || 'Unknown', <CloudServerOutlined/>],['Certificate', cert,<LockOutlined/>],['Firewall',data.firewall || 'Unknown',<SafetyCertificateOutlined/>],['Release',data.version || 'Unknown',<CloudDownloadOutlined/>]].map(([label,value,icon])=><section className="draven-metric" key={String(label)}><div>{icon}<span>{label}</span></div><strong>{value}</strong></section>)}
        </div>
        {data.job && <Alert showIcon type={data.job.state === 'failed' ? 'error' : data.job.state === 'success' ? 'success' : 'info'}
          message={data.job.action + ' · ' + data.job.state} description={data.job.message} />}
        <div className="draven-grid">
          <section className="draven-card draven-domain">
            <div className="draven-card-title"><GlobalOutlined/><div><h2>Domain &amp; TLS</h2><p>Let's Encrypt DNS validation with Cloudflare</p></div><Tag color={data.domain?'green':'default'}>{data.domain || 'Not set'}</Tag></div>
            <div className="draven-form">
              <label>Domain<Input value={domain} placeholder="vpn.example.com" onChange={e=>setDomain(e.target.value)}/></label>
              <label>Email for certificate notices<Input type="email" value={email} placeholder="admin@example.com" onChange={e=>setEmail(e.target.value)}/></label>
              <label className="draven-full">Cloudflare API token<Input.Password autoComplete="off" value={token} placeholder="Scoped DNS edit + zone read token" onChange={e=>setToken(e.target.value)}/></label>
              <label>Zone ID (optional)<Input value={zone} onChange={e=>setZone(e.target.value)} placeholder="Cloudflare zone ID"/></label>
              <label>Public IPv4 (optional)<Input value={ipv4} onChange={e=>setIPv4(e.target.value)} placeholder="203.0.113.10"/></label>
            </div>
            <p className="draven-note">Provide both optional fields to create a missing DNS-only A record. Existing records are never overwritten. Otherwise, create DNS yourself. The token is stored root-only for renewal.</p>
            <div className="draven-ports"><div><small>VPN inbound</small><b>443 / configurable</b></div><div><small>Admin HTTPS</small><b>8443</b></div><div><small>Subscriptions</small><b>2096</b></div></div>
            <Button type="primary" block size="large" disabled={!!busy || !validForm} onClick={()=>setConfirm('domain')}>Configure domain &amp; issue certificate</Button>
          </section>
          <section className="draven-card">
            <div className="draven-card-title"><SafetyCertificateOutlined/><div><h2>Firewall &amp; connectivity</h2><p>UFW — additive rules only</p></div></div>
            <div className="draven-rule"><span>SSH</span><Tag>Preserved</Tag></div>
            <div className="draven-rule"><span>Panel &amp; subscriptions</span><Tag>{data.domain?'Managed':'Local setup'}</Tag></div>
            <div className="draven-rule"><span>Enabled public inbounds</span><Tag color={data.automaticFirewall?'green':'default'}>{data.automaticFirewall?'Auto-sync':'Manual sync'}</Tag></div>
            {data.rules?.length ? <ul className="draven-list">{data.rules.map(rule=><li key={rule}>{rule}</li>)}</ul> : <p className="draven-note">No enabled public inbound rules detected.</p>}
            <p className="draven-note">Cloud-provider firewalls are separate. Closed or obsolete UFW rules are not removed automatically.</p>
            <Button block disabled={!!busy} onClick={()=>setConfirm('firewall')}>Sync allowed ports</Button>
          </section>
          <section className="draven-card">
            <div className="draven-card-title"><DatabaseOutlined/><div><h2>Backups</h2><p>Consistent SQLite database snapshots</p></div></div>
            <p className="draven-note">Saved privately on this server. Download an off-server copy separately.</p>
            <ul className="draven-list">{(data.backups || []).slice(0,4).map(b=><li key={b}>{b}</li>)}</ul>
            <Button block disabled={!!busy} onClick={()=>setConfirm('backup')}>Create backup</Button>
          </section>
          <section className="draven-card">
            <div className="draven-card-title"><CloudDownloadOutlined/><div><h2>Draven-UI updates</h2><p>Managed release packages</p></div></div>
            <div className="draven-rule"><span>Current version</span><b>{data.version}</b></div>
            <div className="draven-rule"><span>Verified staged release</span><Tag color={data.staged?'green':'default'}>{data.staged || 'None'}</Tag></div>
            <p className="draven-note">Stage an approved release using dravenctl. Updating takes a backup and restores the previous binary/database if the health check fails. VPN sessions may briefly disconnect.</p>
            <Button type="primary" block disabled={!!busy || !data.staged} onClick={()=>setConfirm('update')}>Apply staged update</Button>
          </section>
        </div>
        <p className="draven-attribution">Draven-UI is based on 3X-UI (GPL-3.0). Xray Core remains the network engine.</p>
      </>}
      <Modal title={confirm==='domain'?'Configure domain and TLS?':confirm==='update'?'Install the staged update?':confirm==='firewall'?'Allow configured inbound ports?':'Create database backup?'} open={!!confirm} onCancel={()=>setConfirm('')} onOk={()=>void submit(confirm)} okText="Apply">
        {confirm==='domain'? <p>The server will obtain a certificate, enable external HTTPS and restart the panel. After success, reconnect at <b>https://{domain}:8443</b> using your existing panel path. This may briefly disconnect VPN users.</p>:confirm==='update'?<p>Verified package: {data?.staged}. A temporary service outage is expected. The previous installation is restored if validation fails.</p>:confirm==='firewall'?<p>Only configured public ports are added to active UFW. Existing rules, including SSH, are preserved.</p>:<p>Create a private database snapshot on the server.</p>}
      </Modal>
    </div></Layout.Content></Layout></Layout>
  </ConfigProvider>;
}
