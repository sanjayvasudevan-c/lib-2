import React, { useRef, useState, useMemo } from 'react';
import { View, Text, Platform } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { AuthService } from '../../services/authService';
import { QRCodeModal } from '../../components/QRCodeModal';
import { ShelfBooksModal } from '../../components/ShelfBooksModal';
import { AddBookModal } from '../../components/admin/AddBookModal';
import { BookAuditTrailModal } from '../../components/admin/BookAuditTrailModal';
import { TermsModal } from '../../components/admin/TermsModal';
import { LabelSheetModal } from '../../components/admin/LabelSheetModal';
import { ShelfToolsModal } from '../../components/admin/ShelfToolsModal';
import { ShelfAuditPanel } from '../../features/admin/shelf/ShelfAuditPanel';
import { AdminBottomNavBar, AdminNavTab } from '../../components/BottomNavBar';
import { Book, BookInput, ShelfItem } from '../../types';
import { Suggestion } from '../../services/shelf/types';
import { suggestForNewBook } from '../../services/shelf/shelfService';
import { LendingDeskTab } from './LendingDeskTab';
import { CatalogTab } from './CatalogTab';
import { AdminProfileTab } from './AdminProfileTab';
import { useAdminData } from './useAdminData';
import { APP_CONFIG } from '../../config/env';
import { useAdminCatalog } from '../../hooks/useAdminCatalog';
import { useShelfBooks } from '../../hooks/useShelfBooks';
import { GuidedReshelveModal } from './GuidedReshelveModal';
import { ReshelveTab } from './ReshelveTab';
import { LazyAdminCmsHome } from '../../features/admin/cms';
import { LazyTestConsole } from '../../features/lazy';
import type { ConsoleTarget } from '../../features/console/types';

interface AdminShellProps {
  onBack?: () => void;
  onSignOut?: () => void;
}

const SHELF_MEMORY_ON = APP_CONFIG.DATA_PROVIDER === 'api';

export const AdminShell: React.FC<AdminShellProps> = ({ onSignOut }) => {
  const insets = useSafeAreaInsets();
  const {
    books,
    bookTotal,
    borrowedCount,
    categories,
    layout,
    pendingBorrows,
    pendingReturns,
    reshelveQueue,
    busyRequestId,
    actionError,
    dismissActionError,
    reload: loadCatalog,
    approveBorrow: handleApproveBorrow,
    declineBorrow: handleDeclineBorrow,
    confirmReturn: handleConfirmReturn,
    declineReturn: handleDeclineReturn,
    markReshelved: handleMarkReshelved,
    markReshelvedAt: handleMarkReshelvedAt,
    addBook,
    deleteBook: handleDeleteBook,
    moveBookRow: handleMoveBookRow
  } = useAdminData();
  const [searchQuery, setSearchQuery] = useState('');
  const catalogList = useAdminCatalog(searchQuery);
  const [shelfSearch, setShelfSearch] = useState('');
  const [activeTab, setActiveTab] = useState<AdminNavTab>('home');

  // Full-screen 3D map modal & guided reshelve state
  const [mapModalVisible, setMapModalVisible] = useState(false);
  const [guidedReshelveOpen, setGuidedReshelveOpen] = useState(false);
  const [hasDismissedGuideOnce, setHasDismissedGuideOnce] = useState(false);

  const [selectedShelf, setSelectedShelf] = useState<ShelfItem | null>(null);
  const [shelfModalVisible, setShelfModalVisible] = useState(false);
  const shelf = useShelfBooks(shelfModalVisible ? selectedShelf?.shelfId : null, shelfSearch);

  const [showOlderHistory, setShowOlderHistory] = useState(false);

  const [modalVisible, setModalVisible] = useState(false);
  const [qrModalVisible, setQrModalVisible] = useState(false);
  const [selectedBookForQR, setSelectedBookForQR] = useState<Book | null>(null);
  const [termsModalVisible, setTermsModalVisible] = useState(false);
  const [labelsModalVisible, setLabelsModalVisible] = useState(false);
  const [shelfToolsVisible, setShelfToolsVisible] = useState(false);
  const [cmsOpen, setCmsOpen] = useState(false);
  const [consoleOpen, setConsoleOpen] = useState(false); // dev-only test console (APP_CONFIG.TEST_CONSOLE)

  // Book Audit History Modal
  const [auditModalVisible, setAuditModalVisible] = useState(false);
  const [auditBook, setAuditBook] = useState<Book | null>(null);

  // Optional pre-fill for the Add Book modal (set when opened from a shelf row)
  const [addBookInitial, setAddBookInitial] = useState<{
    category?: string;
    shelfId: string;
    row: string;
  } | null>(null);

  const [addSuggestion, setAddSuggestion] = useState<Suggestion | null>(null);
  const [addSuggestionError, setAddSuggestionError] = useState<string | undefined>(undefined);
  const suggestSeq = useRef(0);
  const requestAddSuggestion = (category: string, shelfId: string) => {
    if (!SHELF_MEMORY_ON) return;
    const seq = ++suggestSeq.current;
    suggestForNewBook({ category, hintShelfId: shelfId })
      .then((s) => {
        if (seq !== suggestSeq.current) return;
        setAddSuggestion(s);
        setAddSuggestionError(undefined);
      })
      .catch((e: Error) => {
        if (seq !== suggestSeq.current) return;
        setAddSuggestion(null);
        setAddSuggestionError(e.message);
      });
  };

  const handleSaveBook = async (input: BookInput) => {
    let newBook: Book;
    try {
      newBook = await addBook(input);
    } catch {
      return; // the hook already set a readable actionError; keep the sheet open
    }

    setModalVisible(false);
    await loadCatalog();

    setSelectedBookForQR(newBook);
    setQrModalVisible(true);
  };

  const handleOpenAddFromShelfRow = (shelf: ShelfItem, rowNum: number) => {
    setAddBookInitial({
      category: shelf.category || 'Computer Science',
      shelfId: shelf.shelfId || shelf.id,
      row: String(rowNum)
    });
    setShelfModalVisible(false);
    setModalVisible(true);
  };

  const currentAdmin = AuthService.getCurrentUser();
  const liveAuditBook = auditBook
    ? catalogList.books.find((b) => b.id === auditBook.id) ||
      shelf.books.find((b) => b.id === auditBook.id) ||
      books.find((b) => b.id === auditBook.id) ||
      auditBook
    : null;

  const safeTopPadding = Math.max(insets.top, Platform.OS === 'android' ? 24 : 16);
  const safeBottomPadding = Math.max(insets.bottom, 16);

  const pendingReshelve = useMemo(
    () => reshelveQueue.filter((item) => !item.reshelved),
    [reshelveQueue]
  );

  const activeGuideItem = pendingReshelve[0] || null;
  return (
    <View className="flex-1 bg-appBg relative">
      <View className="flex-1">
        {/* ========================================================= */}
        {/* TAB 1: HOME (SMALL 3D PREVIEW + STATS + BLUE/GREEN QUEUES)*/}
        {/* ========================================================= */}
        {activeTab === 'home' && (
          <LendingDeskTab
            safeTopPadding={safeTopPadding}
            layout={layout}
            books={books}
            totalBooks={bookTotal}
            borrowedCount={borrowedCount}
            pendingBorrows={pendingBorrows}
            pendingReturns={pendingReturns}
            busyRequestId={busyRequestId}
            actionError={actionError}
            activeGuideShelfId={activeGuideItem?.shelfId || null}
            onOpenMap={() => {
              setGuidedReshelveOpen(false);
              setMapModalVisible(true);
            }}
            onDismissError={dismissActionError}
            onApprove={handleApproveBorrow}
            onDeclineBorrow={handleDeclineBorrow}
            onConfirmReturn={handleConfirmReturn}
            onRejectReturn={handleDeclineReturn}
          />
        )}

        {/* ========================================================= */}
        {/* TAB 2: CATALOG INVENTORY                                  */}
        {/* ========================================================= */}
        {activeTab === 'catalog' && (
          <CatalogTab
            safeTopPadding={safeTopPadding}
            books={catalogList.books}
            prefiltered
            hasMore={catalogList.hasMore}
            onLoadMore={catalogList.loadMore}
            totalCount={catalogList.total}
            layout={layout}
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            onAddBook={() => setModalVisible(true)}
            onAudit={(book) => {
              setAuditBook(book);
              setAuditModalVisible(true);
            }}
            onShowQR={(book) => {
              setSelectedBookForQR(book);
              setQrModalVisible(true);
            }}
            onDelete={handleDeleteBook}
          />
        )}

        {/* ========================================================= */}
        {/* TAB 3: RESHELVE (TODAY'S RETURNS + GOOGLE PHOTOS HISTORY) */}
        {/* ========================================================= */}
        {activeTab === 'reshelve' && (
          <ReshelveTab
            safeTopPadding={safeTopPadding}
            layout={layout}
            books={books}
            reshelveQueue={reshelveQueue}
            pendingReshelve={pendingReshelve}
            showOlderHistory={showOlderHistory}
            onToggleOlderHistory={() => setShowOlderHistory(!showOlderHistory)}
            onOpenGuide={() => {
              setGuidedReshelveOpen(true);
              setMapModalVisible(true);
            }}
            onMarkReshelved={handleMarkReshelved}
          />
        )}

        {/* ========================================================= */}
        {/* TAB 4: ADMIN PROFILE (NO STATS NUMBERS, NO FAVORITES)     */}
        {/* ========================================================= */}
        {activeTab === 'profile' && (
          <AdminProfileTab
            safeTopPadding={safeTopPadding}
            currentAdmin={currentAdmin}
            onOpenTerms={() => setTermsModalVisible(true)}
            onOpenLabels={() => setLabelsModalVisible(true)}
            onOpenShelfTools={SHELF_MEMORY_ON ? () => setShelfToolsVisible(true) : undefined}
            onOpenContent={SHELF_MEMORY_ON ? () => setCmsOpen(true) : undefined}
            onOpenConsole={APP_CONFIG.TEST_CONSOLE ? () => setConsoleOpen(true) : undefined}
            onSignOut={() => (onSignOut ? onSignOut() : AuthService.signOut())}
          />
        )}
      </View>

      {/* Bottom Floating Nav Bar */}
      <AdminBottomNavBar
        currentTab={activeTab}
        onSelectTab={(tab) => setActiveTab(tab)}
        pendingCount={pendingReshelve.length}
      />

      {/* ========================================================= */}
      {/* FULL-SCREEN 3D MAP MODAL + GUIDED RESHELVE FLOW           */}
      {/* ========================================================= */}
      <GuidedReshelveModal
        visible={mapModalVisible}
        onRequestClose={() => setMapModalVisible(false)}
        layout={layout}
        selectedShelfId={selectedShelf?.shelfId || null}
        onSelectShelf={(shelf) => {
          setSelectedShelf(shelf);
          setShelfModalVisible(true);
        }}
        safeTopPadding={safeTopPadding}
        safeBottomPadding={safeBottomPadding}
        guidedReshelveOpen={guidedReshelveOpen}
        hasDismissedGuideOnce={hasDismissedGuideOnce}
        pendingReshelve={pendingReshelve}
        activeGuideItem={activeGuideItem}
        onBack={() => {
          setGuidedReshelveOpen(false);
          setMapModalVisible(false);
        }}
        onStartGuide={() => setGuidedReshelveOpen(true)}
        onDismissGuide={() => {
          setGuidedReshelveOpen(false);
          setHasDismissedGuideOnce(true);
        }}
        onMarkReshelved={handleMarkReshelved}
        onMarkReshelvedAt={handleMarkReshelvedAt}
        statusMessage={actionError}
        onGuideComplete={() => {
          setGuidedReshelveOpen(false);
          setHasDismissedGuideOnce(false);
        }}
      />

      {/* Interactive Shelf Books Modal (Admin Mode) */}
      <ShelfBooksModal
        visible={shelfModalVisible}
        shelf={selectedShelf}
        books={shelf.books}
        hasMore={shelf.hasMore}
        onLoadMore={shelf.loadMore}
        totalCount={shelf.total}
        onSearchChange={setShelfSearch}
        adminMode={true}
        onClose={() => {
          setShelfModalVisible(false);
          setShelfSearch('');
        }}
        onAddBookToRow={handleOpenAddFromShelfRow}
        onSelectBook={(book) => {
          setAuditBook(book);
          setAuditModalVisible(true);
        }}
        onSelectBookQR={(book) => {
          setSelectedBookForQR(book);
          setQrModalVisible(true);
        }}
      />

      <BookAuditTrailModal
        visible={auditModalVisible}
        book={liveAuditBook}
        layout={layout}
        onClose={() => setAuditModalVisible(false)}
        onMoveRow={handleMoveBookRow}
      />

      <AddBookModal
        visible={modalVisible}
        categories={categories}
        layout={layout}
        initial={addBookInitial}
        onClose={() => setModalVisible(false)}
        onSave={handleSaveBook}
        suggestion={addSuggestion}
        suggestionError={addSuggestionError}
        onRequestSuggestion={SHELF_MEMORY_ON ? requestAddSuggestion : undefined}
      />

      <TermsModal visible={termsModalVisible} onClose={() => setTermsModalVisible(false)} />
      <LabelSheetModal visible={labelsModalVisible} onClose={() => setLabelsModalVisible(false)} />
      {SHELF_MEMORY_ON ? (
        <ShelfToolsModal
          visible={shelfToolsVisible}
          onClose={() => setShelfToolsVisible(false)}
          auditSection={shelfToolsVisible ? <ShelfAuditPanel /> : undefined}
        />
      ) : null}

      {cmsOpen ? (
        <View className="absolute inset-0 bg-appBg" style={{ paddingTop: safeTopPadding }}>
          <React.Suspense fallback={<Text className="p-4 text-sm text-slate-500">Loading...</Text>}>
            <LazyAdminCmsHome uid={currentAdmin?.uid ?? ''} role="admin" onExit={() => setCmsOpen(false)} />
          </React.Suspense>
        </View>
      ) : null}

      {APP_CONFIG.TEST_CONSOLE && consoleOpen && currentAdmin ? (
        <View className="absolute inset-0 bg-appBg">
          <React.Suspense fallback={<Text className="p-4 text-sm text-slate-500">Loading...</Text>}>
            <LazyTestConsole
              user={currentAdmin}
              host="admin"
              onClose={() => setConsoleOpen(false)}
              onOpen={(target: ConsoleTarget) => {
                setConsoleOpen(false);
                if (target === 'admin:cms') setCmsOpen(true);
                else if (target === 'admin:shelf-tools') setShelfToolsVisible(true);
                else if (target === 'admin:labels') setLabelsModalVisible(true);
              }}
            />
          </React.Suspense>
        </View>
      ) : null}

      <QRCodeModal
        visible={qrModalVisible}
        book={selectedBookForQR}
        onClose={() => setQrModalVisible(false)}
      />
    </View>
  );
};
