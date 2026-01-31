# Front-End Layout Issues - Troubleshooting Report

**Generated**: 2026-01-31  
**Status**: Identified via code review

## Critical Issues

### 1. ⚠️ Label Truncation in Sidebar User Profile
**File**: `src/App.tsx` (Lines 174-178)  
**Severity**: Medium  
**Issue**: User full name and role can be truncated with `truncate` class

```tsx
<p className="text-[10px] font-bold text-white truncate">{user?.full_name || 'User'}</p>
<p className="text-[8px] text-slate-500 uppercase font-black truncate">{user?.role || 'Analyst'}</p>
```

**Problem**: Long names like "Dr. Mohammed Abdullah Al-Rashid" will be cut off as "Dr. Mohammed Abdu..."

**Fix**: Add tooltip on hover or use `overflow-ellipsis` with title attribute

---

### 2. ⚠️ Content Clipping in Signal Cards
**File**: `src/views/Triage.tsx` (Line 107)  
**Severity**: High  
**Issue**: Signal descriptions are clamped to 3 lines without expansion option

```tsx
<p className="text-slate-400 text-xs mb-8 line-clamp-3 leading-relaxed font-medium italic relative z-10">
  "{signal.description || 'No description available.'}"
</p>
```

**Problem**: Critical outbreak information may be hidden from analysts

**Fix**: Add "Read More" button or tooltip to show full description

---

### 3. ⚠️ Notification Message Truncation
**File**: `src/components/NotificationBell.tsx` (Line 171)  
**Severity**: Medium  
**Issue**: Notification messages clamped to 2 lines

```tsx
<p className="text-[10px] text-slate-400 line-clamp-2 mb-2">
  {notification.message}
</p>
```

**Problem**: Important alert details may be hidden

**Fix**: Show full message on hover or in expanded state

---

### 4. ⚠️ Dashboard Metrics Grid Layout
**File**: `src/views/Dashboard.tsx` (Line 66)  
**Severity**: Medium  
**Issue**: 5-column grid creates awkward layout on medium screens

```tsx
<div className="grid grid-cols-1 md:grid-cols-5 gap-6">
```

**Problem**: On tablets (md breakpoint), 5 columns are too cramped

**Fix**: Use responsive grid: `grid-cols-1 sm:grid-cols-2 lg:grid-cols-5`

---

### 5. ⚠️ Fixed-Width Notification Dropdown
**File**: `src/components/NotificationBell.tsx` (Line 116)  
**Severity**: Low  
**Issue**: Fixed width `w-96` can overflow on mobile

```tsx
<div className="absolute right-0 mt-2 w-96 max-h-[600px] overflow-hidden glass-panel rounded-2xl border border-ghi-blue/10 shadow-2xl">
```

**Problem**: Dropdown extends beyond viewport on phones

**Fix**: Use responsive width: `w-96 max-w-[calc(100vw-2rem)]`

---

### 6. ⚠️ Header Stat Cards Overflow
**File**: `src/App.tsx` (Lines 215-230)  
**Severity**: Medium  
**Issue**: Multiple stat cards in header without flex-wrap

```tsx
<div className="flex gap-6 items-center">
  <div className="px-5 py-2.5 glass-panel...">CRITICAL</div>
  <div className="px-5 py-2.5 glass-panel...">PENDING</div>
  <NotificationBell />
</div>
```

**Problem**: On smaller screens, cards can overflow horizontally

**Fix**: Add `flex-wrap` or make responsive with hidden elements on mobile

---

### 7. ⚠️ AI Badge Wrapping Issues
**File**: `src/views/Triage.tsx` (Lines 25-68)  
**Severity**: Low  
**Issue**: Multiple badges with `flex-wrap` but no max-width constraint

```tsx
<div className="flex items-center gap-2 flex-wrap">
  <span className="...">Biohazard Critical</span>
  <div className="ai-badge...">AI: {signal.ai_risk_score}</div>
</div>
```

**Problem**: Long AI summaries in tooltips can extend beyond card boundaries

**Fix**: Add `max-w-xs` or `max-w-sm` to tooltip content

---

## Visual Inspection Checklist

To manually test these issues, check the following:

### Desktop (1920x1080)
- [ ] Sidebar user profile displays full name
- [ ] All header stat cards visible
- [ ] Signal cards show complete information
- [ ] Notification dropdown properly positioned

### Tablet (768x1024)
- [ ] Dashboard metrics grid doesn't look cramped
- [ ] Header stats don't overflow
- [ ] Notification dropdown fits screen
- [ ] Sidebar remains functional

### Mobile (375x667)
- [ ] Notification dropdown doesn't overflow
- [ ] Header is responsive
- [ ] Signal cards are readable
- [ ] All labels are visible

### Edge Cases to Test
- [ ] Very long username (30+ characters)
- [ ] Very long disease name (50+ characters)
- [ ] Signal description with 500+ characters
- [ ] Notification with very long message
- [ ] Multiple AI badges on same signal
- [ ] 10+ notifications in dropdown

---

## Recommended Fixes Priority

1. **HIGH**: Fix signal description truncation (add expand button)
2. **HIGH**: Fix dashboard grid layout for tablets
3. **MEDIUM**: Add tooltips to truncated user names
4. **MEDIUM**: Make notification dropdown responsive
5. **MEDIUM**: Fix header stat card overflow
6. **LOW**: Add max-width to AI tooltips

---

## Testing Commands

```bash
# Start dev server
cd frontend
npm run dev

# Open in browser at different sizes
# Chrome DevTools: Toggle device toolbar (Ctrl+Shift+M)
# Test at: 375px, 768px, 1024px, 1920px widths
```

---

## Additional Notes

- All font sizes use very small values (8px-10px) which may cause readability issues
- Extensive use of `uppercase` and `tracking-widest` increases text width
- Consider adding `title` attributes to truncated elements for accessibility
- Test with actual long data from the backend API
