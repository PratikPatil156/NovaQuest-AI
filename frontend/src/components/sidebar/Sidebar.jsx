import { useState, useRef, useEffect, useMemo, memo } from 'react';

function Sidebar({
  stats,
  user,
  onLogout,
  onUpload,
  onDeleteDoc,
  onResetDb,
  isUploading,
  uploadLabel,
  isResetting,
  isConnecting,
  isOpen,
  onClose,
}) {
  const [isDragOver, setIsDragOver] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const fileInputRef = useRef(null);
  const resetTimerRef = useRef(null);

  const docs = useMemo(() => stats.documents || [], [stats.documents]);
  const filteredDocs = useMemo(() => {
    const trimmedSearch = searchQuery.trim().toLowerCase();
    return trimmedSearch
      ? docs.filter((doc) => doc.toLowerCase().includes(trimmedSearch))
      : docs;
  }, [docs, searchQuery]);

  useEffect(() => () => {
    if (resetTimerRef.current) clearTimeout(resetTimerRef.current);
  }, []);

  const handleDragOver = (e) => {
    e.preventDefault();
    setIsDragOver(true);
  };

  const handleDragLeave = () => setIsDragOver(false);

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragOver(false);
    if (e.dataTransfer.files?.length > 0) {
      onUpload(e.dataTransfer.files);
    }
  };

  const handleFileChange = (e) => {
    if (e.target.files?.length > 0) {
      onUpload(e.target.files);
      e.target.value = '';
    }
  };

  const handleResetClick = () => {
    if (confirmReset) {
      if (resetTimerRef.current) clearTimeout(resetTimerRef.current);
      onResetDb();
      setConfirmReset(false);
      return;
    }
    setConfirmReset(true);
    if (resetTimerRef.current) clearTimeout(resetTimerRef.current);
    resetTimerRef.current = setTimeout(() => setConfirmReset(false), 4000);
  };

  const connectionState = stats.connected
    ? 'online'
    : isConnecting
      ? 'connecting'
      : 'offline';

  return (
    <aside className={`sidebar ${isOpen ? 'is-open' : ''}`} aria-label="Knowledge Base Sidebar">
      <div className="sidebar-header">
        <div className="sidebar-brand-group">
          <div className="logo-container">
            <svg viewBox="0 0 24 24">
              <path d="M12 2c-.1 0-.2.1-.2.2l-1.2 4.4a1 1 0 0 1-.7.7L5.5 8.5c-.1 0-.2.1-.2.2s.1.2.2.2l4.4 1.2c.3.1.6.4.7.7l1.2 4.4c0 .1.1.2.2.2s.2-.1.2-.2l1.2-4.4c.1-.3.4-.6.7-.7l4.4-1.2c.1 0 .2-.1.2-.2s-.1-.2-.2-.2l-4.4-1.2a1 1 0 0 1-.7-.7L12.2 2.2c0-.1-.1-.2-.2-.2z" />
              <path d="M19 15c-.05 0-.1.05-.1.1l-.6 2.2a.5.5 0 0 1-.35.35l-2.2.6c-.05 0-.1.05-.1.1s.05.1.1.1l2.2.6c.15.05.3.2.35.35l.6 2.2c0 .05.05.1.1.1s.1-.05.1-.1l.6-2.2a.5.5 0 0 1 .35-.35l2.2-.6c.05 0 .1-.05.1-.1s-.05-.1-.1-.1l-2.2-.6a.5.5 0 0 1-.35-.35l-.6-2.2c0-.05-.05-.1-.1-.1z" />
            </svg>
          </div>
          <div className="logo-title-group">
            <h1>
              <span className="auth-brand-white">NovaQuest</span>{' '}
              <span className="auth-brand-accent">AI</span>
            </h1>
          </div>
        </div>
        {onClose && (
          <button
            type="button"
            className="sidebar-close-btn"
            onClick={onClose}
            aria-label="Close sidebar"
            title="Close sidebar"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        )}
      </div>

      <div className="sidebar-scrollable-content">
        <div className={`connection-badge is-${connectionState}`}>
          <div className="connection-left">
            <span className={`status-dot ${connectionState === 'online' ? 'connected' : connectionState === 'connecting' ? 'connecting' : 'disconnected'}`} />
            <span>
              {connectionState === 'online'
                ? 'Engine Active'
                : connectionState === 'connecting'
                  ? 'Waking Engine...'
                  : 'Offline'}
            </span>
          </div>
          <span className="connection-tag">
            {connectionState === 'online' ? 'ONLINE' : connectionState === 'connecting' ? 'SYNC' : 'DOWN'}
          </span>
        </div>

        {stats.connected && !stats.has_api_key && (
          <div className="connection-badge api-warning">
            <span>⚠️ GROQ_API_KEY missing in .env</span>
          </div>
        )}

        <div className="metrics-grid">
          <div className="metric-card">
            <div className="metric-title">Managed Files</div>
            <div className="metric-value highlighted">{docs.length}</div>
          </div>
        </div>

        <input
          type="file"
          ref={fileInputRef}
          onChange={handleFileChange}
          multiple
          accept=".pdf,.txt,.md"
          style={{ display: 'none' }}
        />
        <button
          type="button"
          className={`upload-files-btn ${isDragOver ? 'dragover' : ''} ${isUploading ? 'uploading' : ''}`}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          disabled={isUploading}
          title="Upload PDF, TXT, or MD files (click or drag & drop)"
        >
          {isUploading ? (uploadLabel || 'Ingesting files...') : '+ Upload files'}
        </button>

        <div className="doc-manager-section">
          <div className="section-header">
            <span className="section-title">Indexed Documents</span>
          </div>

          {docs.length > 0 && (
            <div className="doc-search-wrapper">
              <svg className="doc-search-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="11" cy="11" r="8" />
                <line x1="21" y1="21" x2="16.65" y2="16.65" />
              </svg>
              <input
                type="text"
                className="doc-search-input"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search documents..."
                aria-label="Search indexed documents"
              />
              {searchQuery && (
                <button
                  type="button"
                  className="doc-search-clear"
                  onClick={() => setSearchQuery('')}
                  title="Clear search"
                  aria-label="Clear document search"
                >
                  ×
                </button>
              )}
            </div>
          )}

          <div className="doc-list">
            {docs.length === 0 ? (
              <div className="doc-empty-state">No documents indexed yet.</div>
            ) : filteredDocs.length > 0 ? (
              filteredDocs.map((doc, idx) => (
                <div key={`${doc}-${idx}`} className="doc-item" title={doc}>
                  <div className="doc-info">
                    <svg className="doc-file-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                      <polyline points="14 2 14 8 20 8" />
                    </svg>
                    <span className="doc-name">{doc}</span>
                  </div>
                  <button
                    className="doc-delete-btn"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteDoc(doc);
                    }}
                    title={`Delete ${doc}`}
                  >
                    <svg viewBox="0 0 24 24">
                      <path fill="currentColor" d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z" />
                    </svg>
                  </button>
                </div>
              ))
            ) : (
              <div className="doc-empty-state">No matching documents.</div>
            )}
          </div>
        </div>
      </div>

      <div className="sidebar-footer">
        <button className="btn btn-danger-outline" onClick={handleResetClick} disabled={isResetting}>
          <svg viewBox="0 0 24 24" width="16" height="16">
            <path fill="currentColor" d="M15 16h2v-2h-2v2zm0-4h2V8h-2v4zM9 16h2V8H9v8zm3-12c-4.97 0-9 4.03-9 9s4.03 9 9 9 9-4.03 9-9-4.03-9-9-9zm0 16c-3.86 0-7-3.14-7-7s3.14-7 7-7 7 3.14 7 7-3.14 7-7 7z" />
          </svg>
          {isResetting ? 'Purging Engine...' : confirmReset ? 'Click to Confirm Wipe!' : 'Wipe Database'}
        </button>

        {user && onLogout && (
          <div className="sidebar-user-row">
            <div className="sidebar-user-meta" title={user.email || 'Account'}>
              <div className="sidebar-user-avatar">{(user.name || 'U').charAt(0).toUpperCase()}</div>
              <div className="sidebar-user-text">
                <span className="sidebar-user-name">{user.name}</span>
                <span className="sidebar-user-sub">{user.email}</span>
              </div>
            </div>
            <button
              type="button"
              className="sidebar-logout-btn"
              onClick={onLogout}
              title="Sign out"
              aria-label="Sign out"
            >
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                <polyline points="16 17 21 12 16 7" />
                <line x1="21" y1="12" x2="9" y2="12" />
              </svg>
            </button>
          </div>
        )}
      </div>
    </aside>
  );
}

export default memo(Sidebar);
