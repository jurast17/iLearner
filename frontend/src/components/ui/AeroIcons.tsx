"use client";

import React from "react";

interface AeroIconProps {
  className?: string;
}

export function AeroOrbLogo({ className = "h-8 w-8" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 36 36" fill="none" className={className} aria-hidden="true">
      <defs>
        <radialGradient id="aeroOrbBase" cx="35%" cy="28%" r="72%">
          <stop offset="0%" stopColor="#8EE4FF" />
          <stop offset="48%" stopColor="#1B88E5" />
          <stop offset="100%" stopColor="#094A99" />
        </radialGradient>
        <linearGradient id="aeroOrbSheen" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.88" />
          <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0.06" />
        </linearGradient>
      </defs>
      <circle cx="18" cy="18" r="16.5" fill="url(#aeroOrbBase)" stroke="#0A54AB" strokeWidth="1.2" />
      <ellipse cx="18" cy="10.5" rx="11.5" ry="6.2" fill="url(#aeroOrbSheen)" />
      <path
        d="M11 13.5C13.6 13.5 16.2 14.3 18 15.7C19.8 14.3 22.4 13.5 25 13.5V24.2C22.4 24.2 19.8 25 18 26.3C16.2 25 13.6 24.2 11 24.2V13.5Z"
        fill="#FFFFFF"
        fillOpacity="0.94"
      />
      <path d="M18 15.7V26.2" stroke="#167FE2" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}

export function AeroProjectsIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="aeroFolderGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#89DBFF" />
          <stop offset="50%" stopColor="#2A95EB" />
          <stop offset="100%" stopColor="#1167C2" />
        </linearGradient>
      </defs>
      <path
        d="M3 6.5C3 5.4 3.9 4.5 5 4.5H9.6L11.4 6.5H19C20.1 6.5 21 7.4 21 8.5V17.5C21 18.6 20.1 19.5 19 19.5H5C3.9 19.5 3 18.6 3 17.5V6.5Z"
        fill="url(#aeroFolderGrad)"
        stroke="#0E59AC"
        strokeWidth="1.2"
      />
      <path d="M4.5 8.5H19.5V11.2C14.5 12.1 9.5 12.1 4.5 11.2V8.5Z" fill="#FFFFFF" fillOpacity="0.42" />
    </svg>
  );
}

export function AeroWorkspaceIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="aeroDocGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#F5FBFF" />
          <stop offset="100%" stopColor="#BAE2FF" />
        </linearGradient>
      </defs>
      <path
        d="M6 3.5H14.5L18.5 7.5V19.5C18.5 20.3 17.8 21 17 21H6C5.2 21 4.5 20.3 4.5 19.5V5C4.5 4.2 5.2 3.5 6 3.5Z"
        fill="url(#aeroDocGrad)"
        stroke="#1B78CE"
        strokeWidth="1.3"
      />
      <path d="M14.5 3.5V7.5H18.5" stroke="#1B78CE" strokeWidth="1.2" fill="#E3F4FF" />
      <path d="M8 11.5H15M8 15H13.5" stroke="#0F5CAD" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export function AeroRequirementsIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="aeroGradCap" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#5CD5FF" />
          <stop offset="100%" stopColor="#0E65BF" />
        </linearGradient>
      </defs>
      <path d="M12 4L21 8.5L12 13L3 8.5L12 4Z" fill="url(#aeroGradCap)" stroke="#0B54A4" strokeWidth="1.2" />
      <path d="M6.5 10.7V15.5C6.5 17.2 9 18.8 12 18.8C15 18.8 17.5 17.2 17.5 15.5V10.7" stroke="#0B54A4" strokeWidth="1.4" />
      <path d="M20 9V15" stroke="#18A538" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

export function AeroResearchIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <radialGradient id="aeroLens" cx="35%" cy="30%" r="68%">
          <stop offset="0%" stopColor="#FFFFFF" />
          <stop offset="55%" stopColor="#B6EAFF" />
          <stop offset="100%" stopColor="#3EA3EE" />
        </radialGradient>
      </defs>
      <circle cx="10.5" cy="10.5" r="6.5" fill="url(#aeroLens)" stroke="#0E5DB3" strokeWidth="1.5" />
      <path d="M7.8 8.3C8.6 7.4 9.9 7 11 7.2" stroke="#FFFFFF" strokeWidth="1.4" strokeLinecap="round" />
      <path d="M15.4 15.4L20 20" stroke="#0B4F99" strokeWidth="2.3" strokeLinecap="round" />
    </svg>
  );
}

export function AeroWritingIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="aeroQuill" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#6CEB85" />
          <stop offset="100%" stopColor="#149433" />
        </linearGradient>
      </defs>
      <path
        d="M19.5 4.2C14.8 4.6 10.6 7.2 8.2 11.4L6.3 17.7L12.6 15.8C16.8 13.4 19.4 9.2 19.5 4.2Z"
        fill="url(#aeroQuill)"
        stroke="#0D6E25"
        strokeWidth="1.2"
      />
      <path d="M5 19.5H19" stroke="#167FE2" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

export function AeroVerificationIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="aeroShield" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#7CF296" />
          <stop offset="52%" stopColor="#28BF4C" />
          <stop offset="100%" stopColor="#11862D" />
        </linearGradient>
      </defs>
      <path
        d="M12 3L19 5.8V11.3C19 15.9 15.9 19.4 12 20.8C8.1 19.4 5 15.9 5 11.3V5.8L12 3Z"
        fill="url(#aeroShield)"
        stroke="#0C6822"
        strokeWidth="1.2"
      />
      <path d="M8.8 12.1L11 14.3L15.4 9.6" stroke="#FFFFFF" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function AeroPresentationsIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="aeroSlide" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#85DBFF" />
          <stop offset="100%" stopColor="#157BE0" />
        </linearGradient>
      </defs>
      <rect x="3.5" y="4.5" width="17" height="11.5" rx="2" fill="url(#aeroSlide)" stroke="#0B57AB" strokeWidth="1.3" />
      <rect x="6" y="7" width="7" height="2" rx="1" fill="#FFFFFF" fillOpacity="0.9" />
      <rect x="6" y="10.5" width="11" height="1.5" rx="0.75" fill="#FFFFFF" fillOpacity="0.68" />
      <path d="M12 16V19.5M8.5 19.5H15.5" stroke="#0B57AB" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

export function AeroSettingsIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="aeroGear" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#EEF8FF" />
          <stop offset="55%" stopColor="#94CCF7" />
          <stop offset="100%" stopColor="#2A84D6" />
        </linearGradient>
      </defs>
      <circle cx="12" cy="12" r="7.2" fill="url(#aeroGear)" stroke="#0F5DAE" strokeWidth="1.4" />
      <circle cx="12" cy="12" r="2.8" fill="#FFFFFF" stroke="#0F5DAE" strokeWidth="1.3" />
    </svg>
  );
}

export function AeroBackupIcon({ className = "h-4 w-4" }: AeroIconProps) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="aeroVault" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#82F09D" />
          <stop offset="100%" stopColor="#169836" />
        </linearGradient>
      </defs>
      <rect x="4" y="5" width="16" height="14" rx="2.5" fill="url(#aeroVault)" stroke="#0D6E25" strokeWidth="1.3" />
      <path d="M12 8.2V14.2M9.5 11.8L12 14.3L14.5 11.8" stroke="#FFFFFF" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M8 16.5H16" stroke="#FFFFFF" strokeWidth="1.4" strokeLinecap="round" />
    </svg>
  );
}
