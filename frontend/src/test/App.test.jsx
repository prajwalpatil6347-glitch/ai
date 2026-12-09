import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ToastProvider } from '../context/ToastContext';
import { AuthProvider } from '../context/AuthContext';
import { AppRoutes } from '../App';
import api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual('../services/api');
  return {
    ...actual,
    default: {
      get: vi.fn(),
      post: vi.fn(),
      put: vi.fn(),
      patch: vi.fn(),
      delete: vi.fn(),
      interceptors: {
        request: { use: vi.fn() },
        response: { use: vi.fn() },
      },
    },
  };
});

function renderAt(route) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <ToastProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>
  );
}

describe('Smart Privacy Document Protector Frontend', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
  });

  it('renders login page and submits credentials', async () => {
    api.post.mockResolvedValueOnce({
      data: {
        access_token: 'tok123',
        refresh_token: 'ref123',
        user: {
          id: 1,
          email: 'user@test.com',
          username: 'tester',
          full_name: 'Test User',
          role: 'user',
          theme_preference: 'dark',
          custom_sensitive_patterns: [],
        },
      },
    });
    api.get.mockResolvedValue({
      data: {
        welcome_name: 'Test User',
        stats: { total_documents: 2, scanned_documents: 1, protected_documents: 1, high_risk_documents: 0 },
        recent_documents: [],
        recent_activities: [],
        risk_chart: [],
        document_type_chart: [],
        unread_count: 0,
      },
    });

    renderAt('/login');
    expect(screen.getByText(/Smart Privacy Protector/i)).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText('you@company.com'), { target: { value: 'user@test.com' } });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), { target: { value: 'Password123!' } });
    fireEvent.click(screen.getByRole('button', { name: /Sign In/i }));

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith('/auth/login', {
        email: 'user@test.com',
        password: 'Password123!',
      });
    });
  });

  it('validates matching passwords on registration page', async () => {
    renderAt('/register');
    fireEvent.change(screen.getByPlaceholderText('Jane Doe'), { target: { value: 'Jane Doe' } });
    fireEvent.change(screen.getByPlaceholderText('janedoe'), { target: { value: 'janedoe' } });
    fireEvent.change(screen.getByPlaceholderText('jane@company.com'), { target: { value: 'jane@company.com' } });
    fireEvent.change(screen.getByPlaceholderText('Min 8 chars, upper, lower, digit'), {
      target: { value: 'Password123!' },
    });
    fireEvent.change(screen.getByPlaceholderText('Re-enter password'), { target: { value: 'Different123!' } });
    fireEvent.click(screen.getByRole('button', { name: /Register/i }));

    expect(await screen.findByText(/Passwords do not match/i)).toBeInTheDocument();
  });

  it('redirects unauthenticated users from protected dashboard to login', async () => {
    renderAt('/dashboard');
    expect(await screen.findByText(/Sign in to your encrypted document vault/i)).toBeInTheDocument();
  });
});
