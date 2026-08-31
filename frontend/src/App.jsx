import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext.jsx';
import LoginPage from './pages/LoginPage.jsx';
import ChatPage from './pages/ChatPage.jsx';
import AdminPage from './pages/AdminPage.jsx';

function RequireAuth({ children }) {
  const { user } = useAuth();
  return user ? children : <LoginPage />;
}

function RequireAdmin({ children }) {
  const { user } = useAuth();
  if (!user) return <LoginPage />;
  return user.role === 'admin' ? children : <Navigate to="/" replace />;
}

function Routed() {
  return (
    <Routes>
      <Route path="/" element={<RequireAuth><ChatPage /></RequireAuth>} />
      <Route path="/admin" element={<RequireAdmin><AdminPage /></RequireAdmin>} />
    </Routes>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routed />
      </BrowserRouter>
    </AuthProvider>
  );
}