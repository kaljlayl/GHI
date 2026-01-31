# Visual Testing Guide - GHI Frontend

## Quick Start

The dev server is already running at: **http://localhost:5173/**

Open this URL in your browser and follow the testing steps below.

---

## Testing Checklist

### 1. Login Page
- [ ] Background map is centered and visible
- [ ] Login card is properly centered
- [ ] Input labels don't overlap with input fields
- [ ] "Username or Email" label is fully visible
- [ ] "Password" label is fully visible
- [ ] Login button text is centered
- [ ] Footer text doesn't overflow

**Test with**:
- Desktop: 1920x1080
- Tablet: 768x1024
- Mobile: 375x667

---

### 2. Sidebar (After Login)
- [ ] GHI logo is centered
- [ ] "Global Health Intelligence" text is readable
- [ ] All navigation items are visible
- [ ] Navigation labels don't overflow
- [ ] User profile section displays correctly
- [ ] **HOVER TEST**: Hover over username - tooltip should show full name
- [ ] **HOVER TEST**: Hover over role - tooltip should show full role
- [ ] Logout button is fully visible

**Edge Case Test**:
- Try with a very long username (if possible, create test user)
- Check if initials are properly calculated

---

### 3. Dashboard View
- [ ] Header displays "DASHBOARD" correctly
- [ ] AI status card is visible
- [ ] Critical signals count is visible
- [ ] Pending triage count is visible
- [ ] Notification bell is visible
- [ ] **RESPONSIVE TEST**: Resize window - stat cards should wrap on smaller screens
- [ ] Metrics grid shows 5 cards on desktop
- [ ] Metrics grid shows 2 cards per row on tablet
- [ ] Metrics grid shows 1 card per row on mobile
- [ ] Scraper status card displays correctly
- [ ] Map loads without errors
- [ ] Hot Zones sidebar is visible
- [ ] Event Stream timeline is visible

**Scroll Test**:
- Scroll the Event Stream - custom scrollbar should appear
- Check if scrollbar is styled correctly

---

### 4. Triage View
- [ ] Filter dropdowns are visible
- [ ] "ALL DISEASES" dropdown works
- [ ] "ALL REGIONS" dropdown works
- [ ] Intel Queue counter is visible
- [ ] Signal cards display in grid (2 columns on desktop)
- [ ] Each signal card shows:
  - [ ] Priority badge
  - [ ] AI badge (if available)
  - [ ] Disease name
  - [ ] Country/location
  - [ ] Source badge
  - [ ] Impact score
  - [ ] Cases, Deaths, Fatal Ratio
  - [ ] Description (3 lines max)
  - [ ] Action buttons (REJECT, INITIATE, SOURCE)

**Hover Tests**:
- [ ] **HOVER**: Hover over signal description - tooltip should show full text
- [ ] **HOVER**: Hover over AI badge - tooltip should show AI summary
- [ ] **HOVER**: Hover over action buttons - they should highlight

**Edge Case Test**:
- Look for signals with very long disease names
- Look for signals with very long descriptions
- Check if text wraps properly or truncates with ellipsis

---

### 5. Notification Bell
- [ ] Bell icon is visible in header
- [ ] Unread count badge appears if there are unread notifications
- [ ] Click bell - dropdown should appear
- [ ] Dropdown should not overflow screen on mobile
- [ ] **RESPONSIVE TEST**: Resize to 375px width - dropdown should fit
- [ ] Notifications list is scrollable
- [ ] Each notification shows:
  - [ ] Title
  - [ ] Message (2 lines max)
  - [ ] Timestamp
  - [ ] Priority badge (if not Normal)
  - [ ] Unread indicator (blue dot)

**Interaction Tests**:
- [ ] Click notification - should navigate to action URL
- [ ] Click "Mark all read" - unread count should update
- [ ] Click outside dropdown - should close

---

### 6. Assessment View
Navigate to: `/assessments` or click "INITIATE RESPONSE" on a signal

- [ ] Assessment form loads
- [ ] All form sections are visible
- [ ] Labels don't overlap with inputs
- [ ] Form is scrollable if content is long

---

### 7. Escalation View
Navigate to: `/escalations`

- [ ] Escalation cards display correctly
- [ ] All labels are visible
- [ ] No text overflow

---

### 8. Dev Center
Navigate to: `/dev-center`

- [ ] Status cards display correctly
- [ ] No layout issues

---

## Common Issues to Look For

### Text Overflow
- ✅ **FIXED**: User name truncation (now has tooltip)
- ✅ **FIXED**: Signal description truncation (now has tooltip)
- ✅ **FIXED**: Header stats wrapping (now responsive)
- ⚠️ **CHECK**: Very long disease names
- ⚠️ **CHECK**: Very long location names
- ⚠️ **CHECK**: AI summary tooltips

### Container Overflow
- ✅ **FIXED**: Notification dropdown on mobile (now has max-width)
- ✅ **FIXED**: Dashboard metrics grid on tablet (now 2 columns)
- ⚠️ **CHECK**: Signal cards on very small screens
- ⚠️ **CHECK**: Map container responsiveness

### Label Issues
- ✅ **FIXED**: All truncated labels now have title attributes
- ⚠️ **CHECK**: Input field labels positioning
- ⚠️ **CHECK**: Badge text wrapping

---

## Browser DevTools Testing

### Chrome DevTools
1. Press `F12` to open DevTools
2. Click "Toggle device toolbar" (Ctrl+Shift+M)
3. Test these viewport sizes:
   - **Mobile**: 375x667 (iPhone SE)
   - **Mobile**: 390x844 (iPhone 12 Pro)
   - **Tablet**: 768x1024 (iPad)
   - **Tablet**: 820x1180 (iPad Air)
   - **Desktop**: 1920x1080
   - **Desktop**: 2560x1440

### Element Inspection
1. Right-click any element
2. Select "Inspect"
3. Check computed styles in DevTools
4. Look for:
   - `overflow: hidden` causing content to be cut off
   - `white-space: nowrap` with `text-overflow: ellipsis`
   - Fixed widths that might cause issues
   - Missing `flex-wrap` on flex containers

---

## Screenshot Locations for Bug Reports

If you find issues, take screenshots of:
1. **Full page view** - Shows overall layout
2. **Zoomed element** - Shows specific defect
3. **DevTools view** - Shows computed styles
4. **Console errors** - Shows any JavaScript errors

Save screenshots to: `d:\ghi-pha\frontend\screenshots\`

---

## Automated Testing (Future)

Consider adding these tests:
- Visual regression testing with Percy or Chromatic
- Accessibility testing with axe-core
- Responsive design testing with BackstopJS
- Cross-browser testing with BrowserStack

---

## Current Status

**Fixes Applied** (2026-01-31):
- ✅ User profile labels now show tooltips on hover
- ✅ Header stats now wrap on smaller screens
- ✅ Dashboard grid now responsive (1/2/5 columns)
- ✅ Notification dropdown now fits mobile screens
- ✅ Signal descriptions now show full text on hover

**Fixes Applied** (2026-02-01):
- ✅ Login form labels now match glass-panel background (rgba(13,13,13,0.95))
- ✅ Login footer now stacks on mobile and wraps gracefully
- ✅ Notification messages now show full text on hover (title attribute)
- ✅ Triage grid now uses lg breakpoint (2 columns on tablets)
- ✅ AI tooltips now have mobile-aware positioning and max-width constraints
- ✅ Escalation view signal details grid now responsive (1/3 columns)

**Known Issues**:
- None currently identified

**Needs Testing**:
- All fixes above need manual verification
- Edge cases with very long text
- Performance with large datasets

