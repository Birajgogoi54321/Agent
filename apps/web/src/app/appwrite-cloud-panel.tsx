"use client";

import { useEffect, useState } from "react";
import { Channel } from "appwrite";
import { api, AppwriteStatus } from "@/lib/api";
import {
  appwriteDatabaseId,
  appwriteRealtime,
  setAppwriteJwt,
} from "@/lib/appwrite";

type CloudUser = {
  $id: string;
  name: string;
  email: string;
};

export function AppwriteCloudPanel() {
  const [status, setStatus] = useState<AppwriteStatus | null>(null);
  const [cloudUser, setCloudUser] = useState<CloudUser | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [activity, setActivity] = useState<string[]>([]);
  const [realtimeStatus, setRealtimeStatus] = useState<"signed-out" | "connecting" | "subscribed" | "unavailable">("signed-out");

  useEffect(() => {
    void api.appwriteStatus()
      .then(setStatus)
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load Appwrite status."));
  }, []);

  useEffect(() => {
    if (!cloudUser) {
      setRealtimeStatus("signed-out");
      return;
    }
    let active = true;
    let unsubscribe: (() => void) | undefined;
    setRealtimeStatus("connecting");
    void appwriteRealtime.subscribe(
      [
        Channel.tablesdb(appwriteDatabaseId).table("tasks").row(),
        Channel.tablesdb(appwriteDatabaseId).table("notifications").row(),
      ],
      (response) => {
        setActivity((current) => [
          `${response.events.join(", ")} · ${new Date().toLocaleTimeString()}`,
          ...current,
        ].slice(0, 20));
      },
    ).then((subscription) => {
      if (!active) {
        void subscription.close();
        return;
      }
      unsubscribe = subscription.close;
      setRealtimeStatus("subscribed");
    }).catch(() => {
      if (!active) return;
      setRealtimeStatus("unavailable");
      setActivity((current) => ["Realtime subscription unavailable; backend events remain persisted.", ...current]);
    });
    return () => {
      active = false;
      if (unsubscribe) void unsubscribe();
    };
  }, [cloudUser]);

  async function connect() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const session = await api.syncAppwriteProfile();
      setAppwriteJwt(session.jwt);
      setCloudUser({
        $id: session.appwrite_user_id,
        name: session.display_name,
        email: session.email,
      });
      setNotice("Appwrite profile synchronized using your authenticated AGENT OS account.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not connect Appwrite Cloud.");
    } finally {
      setBusy(false);
    }
  }

  function disconnect() {
    setAppwriteJwt(null);
    setCloudUser(null);
    setActivity([]);
    setNotice("Appwrite Cloud session disconnected.");
  }

  return (
    <section className="panel appwrite-cloud-panel">
      <div className="panel-heading">
        <div><h2>Appwrite Cloud</h2><p>Connected project: AGENT OS ({status?.project_id ?? "loading"})</p></div>
        <span className={`provider-state ${status?.database_ready && status?.bucket_ready ? "configured" : ""}`}>
          {status ? status.database_ready && status.bucket_ready ? "Resources connected" : status.configured ? "Partial / checking" : "Not configured" : "Loading"}
        </span>
      </div>
      {error && <div className="form-error management-message" role="alert">{error}</div>}
      {notice && <div className="success-message management-message" role="status">{notice}</div>}
      {status && (
        <div className="appwrite-status-grid">
          <div><span>Endpoint</span><strong>{status.endpoint}</strong></div>
          <div><span>Database</span><strong>{status.database_ready ? "Ready" : "Unavailable"}</strong></div>
          <div><span>Media bucket</span><strong>{status.bucket_ready ? "Ready" : "Unavailable"}</strong></div>
          <div><span>Realtime</span><strong>{realtimeStatus === "signed-out" ? "Not connected" : realtimeStatus}</strong></div>
        </div>
      )}
      {cloudUser ? (
        <div className="appwrite-session">
          <div><strong>{cloudUser.name || cloudUser.email}</strong><span>{cloudUser.email}</span></div>
          <button className="secondary-button" onClick={disconnect}>Disconnect cloud</button>
        </div>
      ) : (
        <div className="appwrite-auth">
          <p>Appwrite access is issued by the backend for your signed-in AGENT OS account; provider credentials stay server-side.</p>
          <button className="primary-button provider-save" onClick={() => void connect()} disabled={busy || !status?.configured}>
            {busy ? "Connecting…" : "Connect Appwrite"}
          </button>
        </div>
      )}
      {activity.length > 0 && (
        <div className="appwrite-realtime">
          <strong>Live Appwrite activity</strong>
          {activity.map((item, index) => <p key={`${item}-${index}`}>{item}</p>)}
        </div>
      )}
    </section>
  );
}
