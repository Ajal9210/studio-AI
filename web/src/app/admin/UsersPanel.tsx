"use client";

import { FormEvent, useEffect, useState } from "react";

type AdminUser = {
  id: string;
  email: string;
  display_name: string | null;
  role: "user" | "staff" | "admin" | string;
  is_active: boolean;
  email_verified: boolean;
  created_at: string;
};
type UsersResponse = { total: number; limit: number; offset: number; users: AdminUser[] };

const PAGE_SIZE = 25;

async function requestUsers(search: string, offset: number): Promise<UsersResponse> {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
  if (search.trim()) params.set("search", search.trim());
  const response = await fetch("/api/v1/admin/users?" + params.toString(), {
    credentials: "include",
    cache: "no-store",
    headers: { Accept: "application/json" },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Foydalanuvchilar ro‘yxatini yuklab bo‘lmadi.");
  }
  return data as UsersResponse;
}

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Noma’lum"
    : date.toLocaleDateString("uz-UZ", { year: "numeric", month: "short", day: "numeric" });
}

function roleLabel(role: string) {
  if (role === "admin") return "Owner";
  if (role === "staff") return "Staff";
  return "User";
}

export default function UsersPanel() {
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<UsersResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let active = true;
    requestUsers(search, offset)
      .then(data => {
        if (active) {
          setResult(data);
          setError("");
        }
      })
      .catch(err => {
        if (active) setError(err instanceof Error ? err.message : "Noma’lum xatolik yuz berdi.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [search, offset, reloadKey]);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    setOffset(0);
    setSearch(searchInput.trim());
    setReloadKey(value => value + 1);
  }

  const total = result?.total ?? 0;
  const first = total === 0 ? 0 : offset + 1;
  const last = Math.min(offset + PAGE_SIZE, total);

  return (
    <section className="admin-users-wrap" aria-labelledby="admin-users-title">
      <div className="admin-users-toolbar">
        <div>
          <span className="admin-eyebrow">ACCOUNT DIRECTORY</span>
          <h2 id="admin-users-title">Foydalanuvchilar</h2>
          <p>Hisoblar, rollar va xavfsizlik holati. Ushbu bosqich faqat ko‘rish rejimida.</p>
        </div>
        <span className="admin-panel-tag">{result ? result.total.toLocaleString("uz-UZ") + " TA HISOB" : "API RO‘YXATI"}</span>
      </div>

      <form className="admin-users-search" onSubmit={submitSearch}>
        <label className="admin-users-search-field">
          <span aria-hidden="true">⌕</span>
          <input
            value={searchInput}
            onChange={event => setSearchInput(event.target.value)}
            placeholder="Ism yoki email bo‘yicha qidirish"
            maxLength={120}
            aria-label="Ism yoki email bo‘yicha qidirish"
          />
        </label>
        <button className="admin-primary" type="submit" disabled={loading}>Qidirish</button>
        <button className="admin-secondary" type="button" onClick={() => { setLoading(true); setError(""); setSearchInput(""); setSearch(""); setOffset(0); setReloadKey(value => value + 1); }} disabled={loading && !search}>Tozalash</button>
        <button className="admin-secondary" type="button" onClick={() => { setLoading(true); setError(""); setReloadKey(value => value + 1); }} disabled={loading}>↻ Yangilash</button>
      </form>

      {error && (
        <div className="admin-users-error" role="alert">
          <span>{error}</span>
          <button className="admin-secondary" type="button" onClick={() => { setLoading(true); setError(""); setReloadKey(value => value + 1); }}>Qayta urinish</button>
        </div>
      )}

      <div className="admin-users-table-wrap">
        <table className="admin-users-table">
          <thead>
            <tr>
              <th>Foydalanuvchi</th>
              <th>Rol</th>
              <th>Email tasdig‘i</th>
              <th>Hisob holati</th>
              <th>Ro‘yxatdan o‘tgan</th>
            </tr>
          </thead>
          <tbody>
            {loading && !result ? (
              <tr><td colSpan={5} className="admin-users-empty">Ro‘yxat yuklanmoqda...</td></tr>
            ) : result?.users.length ? result.users.map(user => (
              <tr key={user.id}>
                <td>
                  <div className="admin-user-identity">
                    <span className="admin-user-avatar">{(user.display_name || user.email || "U").slice(0, 1).toUpperCase()}</span>
                    <span><b>{user.display_name || "Ism ko‘rsatilmagan"}</b><small>{user.email}</small></span>
                  </div>
                </td>
                <td><span className={"admin-user-role " + user.role}>{roleLabel(user.role)}</span></td>
                <td><span className={"admin-user-verified " + (user.email_verified ? "yes" : "no")}>{user.email_verified ? "Tasdiqlangan" : "Tasdiqlanmagan"}</span></td>
                <td><span className={"admin-user-active " + (user.is_active ? "yes" : "no")}><i />{user.is_active ? "Faol" : "Nofaol"}</span></td>
                <td className="admin-user-date">{formatDate(user.created_at)}</td>
              </tr>
            )) : (
              <tr><td colSpan={5} className="admin-users-empty">{loading ? "Yangilanmoqda..." : search ? "Qidiruv bo‘yicha hisob topilmadi." : "Hozircha foydalanuvchilar yo‘q."}</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="admin-users-pagination">
        <span>{total ? `${first}–${last} / ${total} ta hisob` : "Hisoblar yo‘q"}</span>
        <div>
          <button className="admin-secondary" type="button" onClick={() => { setLoading(true); setOffset(value => Math.max(0, value - PAGE_SIZE)); }} disabled={loading || offset === 0}>← Oldingi</button>
          <button className="admin-secondary" type="button" onClick={() => { setLoading(true); setOffset(value => value + PAGE_SIZE); }} disabled={loading || offset + PAGE_SIZE >= total}>Keyingi →</button>
        </div>
      </div>

      <div className="admin-bottom-note">
        <span>ⓘ</span>
        <p>Bu modul hisoblarni faqat ko‘rsatadi. Rolni o‘zgartirish, hisobni o‘chirish yoki bloklash funksiyalari xavfsizlik auditi va alohida tasdiqlashsiz yoqilmaydi.</p>
      </div>
    </section>
  );
}
