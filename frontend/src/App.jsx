import { useState, useEffect, useCallback } from 'react';
import Sidebar from './components/Sidebar';
import ChatWindow from './components/ChatWindow';
import AuthPage from './components/AuthPage';

const TOKEN_STORAGE_KEY = 'novaquest_auth_token';
const USER_STORAGE_KEY = 'novaquest_auth_user';

const createMessageId = () =>
  typeof crypto !== 'undefined' && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;

const getChatHistoryKey = (userId) => `novaquest_chat_history_${userId || 'guest'}`;

const loadSavedMessages = (userId) => {
  try {
    const saved = localStorage.getItem(getChatHistoryKey(userId));
    const parsed = saved ? JSON.parse(saved) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_STORAGE_KEY) || '');
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem(USER_STORAGE_KEY);
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [isCheckingAuth, setIsCheckingAuth] = useState(() => Boolean(localStorage.getItem(TOKEN_STORAGE_KEY)));

  const [stats, setStats] = useState({
    connected: false,
    has_api_key: false,
    chunk_count: 0,
    documents: []
  });

  const [messages, setMessages] = useState(() => loadSavedMessages(user?.id));
  const [isUploading, setIsUploading] = useState(false);
  const [isResetting, setIsResetting] = useState(false);
  const [isLoading, setIsLoading] = useState(false);

  const handleLogout = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(USER_STORAGE_KEY);
    setToken('');
    setUser(null);
    setMessages([]);
    setStats({
      connected: false,
      has_api_key: false,
      chunk_count: 0,
      documents: []
    });
  }, []);

  const handleAuthSuccess = useCallback((accessToken, authUser) => {
    localStorage.setItem(TOKEN_STORAGE_KEY, accessToken);
    localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(authUser));
    setToken(accessToken);
    setUser(authUser);
    setMessages(loadSavedMessages(authUser?.id));
    setIsCheckingAuth(false);
  }, []);

  const authFetch = useCallback(async (url, options = {}) => {
    const headers = new Headers(options.headers || {});
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
    const response = await fetch(url, { ...options, headers });
    if (response.status === 401) {
      handleLogout();
    }
    return response;
  }, [token, handleLogout]);

  // Verify existing stored token on initial mount
  useEffect(() => {
    let isMounted = true;
    if (!token) {
      return undefined;
    }

    const verifySession = async () => {
      try {
        const response = await fetch('/api/auth/me', {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!isMounted) return;
        if (response.ok) {
          const data = await response.json();
          if (isMounted && data.user) {
            setUser(data.user);
            localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(data.user));
          }
        } else if (response.status === 401) {
          handleLogout();
        }
      } catch (error) {
        console.error('Session verification error:', error);
      } finally {
        if (isMounted) {
          setIsCheckingAuth(false);
        }
      }
    };

    verifySession();
    return () => {
      isMounted = false;
    };
  }, [token, handleLogout]);

  // Save messages to localStorage scoped per user whenever they change
  useEffect(() => {
    if (!user?.id) return;
    try {
      localStorage.setItem(getChatHistoryKey(user.id), JSON.stringify(messages));
    } catch (error) {
      console.error('Failed to save chat history:', error);
    }
  }, [messages, user?.id]);

  // Fetch workspace stats when authenticated
  useEffect(() => {
    if (!token || !user) return undefined;
    let isMounted = true;

    const loadStats = async () => {
      try {
        const response = await authFetch('/api/stats');
        if (!isMounted) return;
        if (response.ok) {
          const data = await response.json();
          if (isMounted) setStats(data);
        } else {
          setStats(prev => ({ ...prev, connected: false }));
        }
      } catch (error) {
        console.error('API Connection Error:', error);
        if (isMounted) {
          setStats(prev => ({ ...prev, connected: false }));
        }
      }
    };

    loadStats();
    const interval = setInterval(loadStats, 60000);
    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, [token, user, authFetch]);

  // Multi-file upload ingestion pipeline handler
  const handleUpload = async (files) => {
    if (files.length === 0) return;
    setIsUploading(true);

    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
      formData.append('files', files[i]);
    }

    try {
      const response = await authFetch('/api/upload', {
        method: 'POST',
        body: formData,
      });

      if (response.ok) {
        const result = await response.json();
        setStats(prev => ({
          ...prev,
          connected: true,
          chunk_count: result.chunk_count,
          documents: result.documents
        }));
        if (result.summary?.failed_count > 0) {
          const failedDetails = (result.details || [])
            .filter(d => d.status === 'failed')
            .map(d => `${d.filename}: ${d.error}`)
            .join('\n');
          alert(`Some files failed to ingest:\n${failedDetails}`);
        }
      } else if (response.status !== 401) {
        const errorData = await response.json();
        alert(`Ingestion failed: ${errorData.detail || 'Server error'}`);
      }
    } catch (error) {
      console.error('Error uploading files:', error);
      alert('Network error uploading files. Ensure the FastAPI backend is running.');
    } finally {
      setIsUploading(false);
    }
  };

  // Single-file deletion handler
  const handleDeleteDoc = async (filename) => {
    try {
      const response = await authFetch(`/api/documents/${encodeURIComponent(filename)}`, {
        method: 'DELETE',
      });

      if (response.ok) {
        const result = await response.json();
        setStats(prev => ({
          ...prev,
          connected: true,
          chunk_count: result.chunk_count,
          documents: result.documents
        }));
      } else if (response.status !== 401) {
        alert('Could not delete document.');
      }
    } catch (error) {
      console.error('Error deleting document:', error);
    }
  };

  // Quantum database wipe reset handler
  const handleResetDb = async () => {
    setIsResetting(true);
    try {
      const response = await authFetch('/api/reset', {
        method: 'POST',
      });

      if (response.ok) {
        setStats(prev => ({
          ...prev,
          connected: true,
          chunk_count: 0,
          documents: []
        }));
        setMessages([]);
      } else if (response.status !== 401) {
        alert('Error resetting database.');
      }
    } catch (error) {
      console.error('Error resetting DB:', error);
    } finally {
      setIsResetting(false);
    }
  };

  // Delete a specific message or Q&A pair by index
  const handleDeleteMessage = (indexToDelete) => {
    setMessages(prev => {
      const targetMsg = prev[indexToDelete];
      if (targetMsg && targetMsg.role === 'user' && prev[indexToDelete + 1] && prev[indexToDelete + 1].role === 'assistant') {
        return prev.filter((_, idx) => idx !== indexToDelete && idx !== indexToDelete + 1);
      }
      return prev.filter((_, idx) => idx !== indexToDelete);
    });
  };

  // Clear all messages
  const handleClearMessages = () => {
    setMessages([]);
  };

  // Load sample documentation handler
  const handleLoadSample = async () => {
    setIsUploading(true);
    try {
      const response = await authFetch('/api/load-sample', {
        method: 'POST',
      });

      if (response.ok) {
        const result = await response.json();
        setStats(prev => ({
          ...prev,
          connected: true,
          chunk_count: result.chunk_count,
          documents: result.documents
        }));
      } else if (response.status !== 401) {
        const errorData = await response.json();
        alert(`Failed to load sample: ${errorData.detail || 'Unknown error'}`);
      }
    } catch (error) {
      console.error('Error loading sample guide:', error);
    } finally {
      setIsUploading(false);
    }
  };

  // Chat prompting query execution
  const handleSend = async (queryText) => {
    const userMessage = { id: createMessageId(), role: 'user', content: queryText };
    setMessages(prev => [...prev, userMessage]);
    setIsLoading(true);

    try {
      const response = await authFetch('/api/query', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ query: queryText }),
      });

      if (response.ok) {
        const result = await response.json();
        const assistantMessage = {
          id: createMessageId(),
          role: 'assistant',
          content: result.answer
        };
        setMessages(prev => [...prev, assistantMessage]);
      } else if (response.status !== 401) {
        let errDetail = 'The retrieval synthesis system encountered an internal execution exception.';
        try {
          const errorData = await response.json();
          if (errorData.detail) errDetail = errorData.detail;
        } catch {
          // Ignore non-JSON error responses
        }
        const assistantMessage = {
          id: createMessageId(),
          role: 'assistant',
          content: `❌ **Quantum Core Connection Fault:** ${errDetail}`
        };
        setMessages(prev => [...prev, assistantMessage]);
      }
    } catch (error) {
      console.error('Error querying engine:', error);
      const assistantMessage = {
        id: createMessageId(),
        role: 'assistant',
        content: '❌ **Network Connection Fault:** Could not establish communication links with the backend services. Verify the server is running on port `8000`.'
      };
      setMessages(prev => [...prev, assistantMessage]);
    } finally {
      setIsLoading(false);
    }
  };

  if (isCheckingAuth && !user) {
    return (
      <div className="auth-loading-screen">
        <div className="typing-indicator">
          <div className="typing-dot"></div>
          <div className="typing-dot"></div>
          <div className="typing-dot"></div>
        </div>
      </div>
    );
  }

  if (!token || !user) {
    return <AuthPage onAuthSuccess={handleAuthSuccess} />;
  }

  return (
    <div className="app-container">
      <Sidebar 
        stats={stats}
        user={user}
        onLogout={handleLogout}
        onUpload={handleUpload}
        onDeleteDoc={handleDeleteDoc}
        onResetDb={handleResetDb}
        isUploading={isUploading}
        isResetting={isResetting}
      />
      <ChatWindow 
        messages={messages}
        onSend={handleSend}
        isLoading={isLoading}
        onLoadSample={handleLoadSample}
        hasDocs={stats.chunk_count > 0}
        onDeleteMessage={handleDeleteMessage}
        onClearMessages={handleClearMessages}
      />
    </div>
  );
}
