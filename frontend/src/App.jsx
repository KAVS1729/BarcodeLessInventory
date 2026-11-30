import React, { useState, useEffect, useRef } from 'react';
import {
  Mic, MicOff, Volume2, ArrowLeft, RefreshCw, Undo2, CheckCircle2,
  AlertTriangle, Package, Store, TrendingUp, Bell, FileText, ChevronRight,
  Plus, Search, Edit3, Trash2, X
} from 'lucide-react';
import { apiRequest } from './services/api';

export default function App() {
  // Auth state
  const [token, setToken] = useState(localStorage.getItem('voicestock_token') || '');
  const [user, setUser] = useState(JSON.parse(localStorage.getItem('voicestock_user') || 'null'));
  const [activeTab, setActiveTab] = useState('voice'); // voice | stock | supplier | alerts | attention | dashboard

  // Language selection modal (First use)
  const [showLangModal, setShowLangModal] = useState(false);

  // Voice Pipeline State
  const [spokenText, setSpokenText] = useState('');
  const [isListening, setIsListening] = useState(false);
  const [speechSupported, setSpeechSupported] = useState(false);
  const [translation, setTranslation] = useState(null); // { voice_input_id, english_text, detected_language, ... }
  const [matchedCard, setMatchedCard] = useState(null); // { tier, summary_prompt, lines, ... }
  const [lastUndoData, setLastUndoData] = useState(null);
  const [undoTimer, setUndoTimer] = useState(0);
  const [toastMessage, setToastMessage] = useState('');
  const [loading, setLoading] = useState(false);

  // Data states
  const [stockList, setStockList] = useState([]);
  const [stockFilter, setStockFilter] = useState('all'); // all | loose | packed | low
  const [suppliers, setSuppliers] = useState([]);
  const [selectedSupplierId, setSelectedSupplierId] = useState(null);
  const [supplierSheet, setSupplierSheet] = useState(null);
  const [priceAlerts, setPriceAlerts] = useState([]);
  const [needsAttention, setNeedsAttention] = useState([]);
  const [dashboardStats, setDashboardStats] = useState(null);

  // Product Management & Stock Adjustment States
  const [showAddProductModal, setShowAddProductModal] = useState(false);
  const [editingProduct, setEditingProduct] = useState(null);
  const [stockSearchQuery, setStockSearchQuery] = useState('');
  const [newProductForm, setNewProductForm] = useState({
    name: '',
    category: 'Groceries',
    brand: 'Store Brand',
    size_or_variant: 'Standard',
    is_loose: false,
    display_unit: 'pcs',
    packed_stock: '0',
    loose_stock: '0',
    cost_price: '0',
    selling_price: '0',
    reorder_level: '5',
  });
  const [editStockValue, setEditStockValue] = useState('');
  const [editSellPrice, setEditSellPrice] = useState('');
  const [editCostPrice, setEditCostPrice] = useState('');

  // Web Speech recognition & MediaRecorder refs & Auto-send timer
  const recognitionRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const audioChunksRef = useRef([]);
  const typingTimerRef = useRef(null);
  const inputRef = useRef(null);

  // Init
  useEffect(() => {
    if (token) {
      loadUserData();
    }
  }, [token]);

  // Speech Recognition setup (Web Speech API fallback for ta-IN, hi-IN, en-IN)
  useEffect(() => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition) {
      const recognition = new SpeechRecognition();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = user?.preferred_language === 'ta' ? 'ta-IN' : (user?.preferred_language === 'hi' ? 'hi-IN' : 'en-IN');

      recognition.onresult = (event) => {
        let transcript = '';
        for (let i = event.resultIndex; i < event.results.length; i++) {
          transcript += event.results[i][0].transcript;
        }
        setSpokenText(transcript);
        resetAutoTrigger(transcript);
      };

      recognition.onerror = () => setIsListening(false);
      recognition.onend = () => setIsListening(false);
      recognitionRef.current = recognition;
      setSpeechSupported(true);
    }
  }, [user]);

  // Undo 60s countdown
  useEffect(() => {
    let interval = null;
    if (undoTimer > 0) {
      interval = setInterval(() => {
        setUndoTimer(prev => prev - 1);
      }, 1000);
    } else {
      setLastUndoData(null);
    }
    return () => clearInterval(interval);
  }, [undoTimer]);

  const showToast = (msg, speakLang = 'en') => {
    setToastMessage(msg);
    if ('speechSynthesis' in window) {
      const utter = new SpeechSynthesisUtterance(msg);
      utter.lang = speakLang === 'ta' ? 'ta-IN' : (speakLang === 'hi' ? 'hi-IN' : 'en-IN');
      window.speechSynthesis.speak(utter);
    }
    setTimeout(() => setToastMessage(''), 4000);
  };

  const loadUserData = async () => {
    try {
      const me = await apiRequest('/auth/me');
      setUser(me);
      localStorage.setItem('voicestock_user', JSON.stringify(me));
      if (!me.preferred_language) {
        setShowLangModal(true);
      }
    } catch (err) {
      handleLogout();
    }
  };

  const handleLogin = async (email, password) => {
    setLoading(true);
    try {
      const res = await apiRequest('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      localStorage.setItem('voicestock_token', res.access_token);
      localStorage.setItem('voicestock_user', JSON.stringify(res.user));
      setToken(res.access_token);
      setUser(res.user);
      if (!res.user.preferred_language) {
        setShowLangModal(true);
      }
    } catch (err) {
      alert(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = () => {
    localStorage.removeItem('voicestock_token');
    localStorage.removeItem('voicestock_user');
    setToken('');
    setUser(null);
  };

  const handleSetLanguage = async (lang) => {
    try {
      const updated = await apiRequest('/auth/language', {
        method: 'PATCH',
        body: JSON.stringify({ preferred_language: lang }),
      });
      setUser(updated);
      localStorage.setItem('voicestock_user', JSON.stringify(updated));
      setShowLangModal(false);
      showToast(lang === 'ta' ? 'மொழி சேமிக்கப்பட்டது' : (lang === 'hi' ? 'भाषा चुनी गई' : 'Language saved'));
    } catch (err) {
      alert(err.message);
    }
  };

  // Step 1: Voice / Typing Auto Trigger (1.5s delay)
  const resetAutoTrigger = (text) => {
    if (typingTimerRef.current) clearTimeout(typingTimerRef.current);
    if (text && text.trim().length > 3) {
      typingTimerRef.current = setTimeout(() => {
        handleTranslateAndParse(text);
      }, 1500);
    }
  };

  const toggleMic = async () => {
    if (isListening) {
      // Stop listening
      try {
        recognitionRef.current?.stop();
      } catch (e) {}

      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.stop();
      }
      setIsListening(false);
    } else {
      setSpokenText('');
      audioChunksRef.current = [];

      // 1. Capture real audio via MediaRecorder for Wispr Flow STT
      try {
        if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          const mediaRecorder = new MediaRecorder(stream);
          mediaRecorder.ondataavailable = (e) => {
            if (e.data && e.data.size > 0) {
              audioChunksRef.current.push(e.data);
            }
          };
          mediaRecorder.onstop = async () => {
            stream.getTracks().forEach((track) => track.stop());
            if (audioChunksRef.current.length > 0) {
              const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' });
              await sendAudioToWisprStt(audioBlob);
            }
          };
          mediaRecorder.start(250);
          mediaRecorderRef.current = mediaRecorder;
        }
      } catch (err) {
        console.warn('Microphone access note:', err);
      }

      // 2. Start Web Speech recognition for live interim transcription
      try {
        recognitionRef.current?.start();
      } catch (e) {}

      setIsListening(true);
    }
  };

  const sendAudioToWisprStt = async (audioBlob) => {
    try {
      const formData = new FormData();
      formData.append('file', audioBlob, 'recording.webm');
      const res = await apiRequest('/voice/stt', {
        method: 'POST',
        body: formData,
        isFormData: true,
      });
      if (res.transcript && res.transcript.trim()) {
        setSpokenText(res.transcript);
        handleTranslateAndParse(res.transcript);
      }
    } catch (e) {
      console.warn('Wispr STT error, falling back to browser text:', e);
    }
  };

  // Step 2 & 3: Translate -> Parse -> Match
  const handleTranslateAndParse = async (rawInput) => {
    if (typingTimerRef.current) clearTimeout(typingTimerRef.current);
    if (!rawInput || !rawInput.trim()) return;
    setLoading(true);
    try {
      // Step 2: POST /voice/translate
      const trans = await apiRequest('/voice/translate', {
        method: 'POST',
        body: JSON.stringify({
          original_text: rawInput,
          preferred_language: user?.preferred_language,
        }),
      });
      setTranslation(trans);

      // Step 3: POST /voice/parse
      const parseRes = await apiRequest('/voice/parse', {
        method: 'POST',
        body: JSON.stringify({
          voice_input_id: trans.voice_input_id,
          english_text: trans.english_text,
          original_text: rawInput,
        }),
      });

      if (parseRes.intent === 'SUPPLIER_QUERY') {
        setSelectedSupplierId(parseRes.matched_supplier_id);
        setSupplierSheet(parseRes.supplier_query_result);
        setMatchedCard(parseRes);
        showToast(parseRes.summary_prompt, user?.preferred_language);
      } else {
        setMatchedCard(parseRes);
        showToast(parseRes.summary_prompt, user?.preferred_language);
      }
    } catch (err) {
      showToast('Please say again');
    } finally {
      setLoading(false);
    }
  };

  // Step 6: Save / Confirm (Idempotent single transaction)
  const handleConfirmCard = async (tapCount = 1) => {
    if (typingTimerRef.current) clearTimeout(typingTimerRef.current);
    if (!matchedCard || !translation) return;
    setLoading(true);
    const idempotencyKey = `voice_${translation.voice_input_id}_${Date.now()}`;
    try {
      const confirmPayload = {
        voice_input_id: translation.voice_input_id,
        intent: matchedCard.intent,
        vendor_name: matchedCard.vendor_name,
        bill_total_inr: matchedCard.bill_total_inr,
        idempotency_key: idempotencyKey,
        taps_count: tapCount,
        lines: matchedCard.lines.map(l => ({
          intent: l.intent,
          raw_text: l.raw_text,
          item_name: l.item_name,
          size_or_variant: l.size_or_variant,
          quantity: l.quantity,
          unit: l.unit,
          unit_cost_inr: l.unit_cost_inr,
          line_total_inr: l.line_total_inr,
          matched_product_id: l.matched_product_id,
          confidence: l.confidence,
          check_bill: l.check_bill,
          save_as_alias: l.save_as_alias,
          create_temp_item: l.confidence === 'red',
        })),
      };

      const res = await apiRequest('/voice/confirm', {
        method: 'POST',
        body: JSON.stringify(confirmPayload),
      });

      setLastUndoData({
        voice_input_id: translation.voice_input_id,
        summary: res.message,
      });
      setUndoTimer(60);

      showToast(res.message, user?.preferred_language);
      setMatchedCard(null);
      setTranslation(null);
      setSpokenText('');

      // Immediately refresh live stock, price alerts and dashboard
      loadStock();
      loadPriceAlerts();
      if (user?.role === 'owner') {
        loadDashboardStats();
      }

      // Automatically refresh suggested reorders if supplier reorder sheet is active
      const activeSupId = selectedSupplierId || (supplierSheet && supplierSheet.supplier_id);
      if (activeSupId) {
        apiRequest(`/inventory/suppliers/${activeSupId}/order-sheet`)
          .then(sheet => setSupplierSheet(sheet))
          .catch(() => {});
      }
    } catch (err) {
      alert(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleUndo = async () => {
    if (!lastUndoData) return;
    setLoading(true);
    try {
      await apiRequest(`/voice/undo/${lastUndoData.voice_input_id}`, { method: 'POST' });
      showToast('Undone. Stock restored.');
      setLastUndoData(null);
      setUndoTimer(0);
      // Immediately refresh live stock
      loadStock();
      if (user?.role === 'owner') {
        loadDashboardStats();
      }
    } catch (err) {
      alert(err.message);
    } finally {
      setLoading(false);
    }
  };

  // Loaders for Tabs
  const loadStock = async () => {
    try {
      const data = await apiRequest(`/inventory/stock?view_type=${stockFilter}`);
      setStockList(data);
    } catch (e) {}
  };

  const handleCreateProduct = async (e) => {
    e.preventDefault();
    if (!newProductForm.name.trim()) return;
    setLoading(true);
    try {
      const res = await apiRequest('/inventory/products', {
        method: 'POST',
        body: JSON.stringify({
          name: newProductForm.name.trim(),
          category: newProductForm.category,
          brand: newProductForm.brand,
          size_or_variant: newProductForm.size_or_variant,
          is_loose: newProductForm.is_loose,
          display_unit: newProductForm.display_unit,
          packed_stock: parseFloat(newProductForm.packed_stock || 0),
          loose_stock: parseFloat(newProductForm.loose_stock || 0),
          cost_price: parseFloat(newProductForm.cost_price || 0),
          selling_price: parseFloat(newProductForm.selling_price || 0),
          reorder_level: parseFloat(newProductForm.reorder_level || 5),
        }),
      });
      showToast(`Added ${res.name} to inventory!`);
      setShowAddProductModal(false);
      setNewProductForm({
        name: '',
        category: 'Groceries',
        brand: 'Store Brand',
        size_or_variant: 'Standard',
        is_loose: false,
        display_unit: 'pcs',
        packed_stock: '0',
        loose_stock: '0',
        cost_price: '0',
        selling_price: '0',
        reorder_level: '5',
      });
      loadStock();
    } catch (err) {
      alert(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleUpdateProductStock = async (e) => {
    e.preventDefault();
    if (!editingProduct) return;
    setLoading(true);
    try {
      const res = await apiRequest(`/inventory/products/${editingProduct.id}/stock`, {
        method: 'PATCH',
        body: JSON.stringify({
          new_stock: parseFloat(editStockValue || 0),
          selling_price: editSellPrice ? parseFloat(editSellPrice) : undefined,
          cost_price: editCostPrice ? parseFloat(editCostPrice) : undefined,
        }),
      });
      showToast(res.message);
      setEditingProduct(null);
      loadStock();
    } catch (err) {
      alert(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteProduct = async (productId, productName) => {
    if (!window.confirm(`Are you sure you want to remove "${productName}" from inventory?`)) return;
    setLoading(true);
    try {
      const res = await apiRequest(`/inventory/products/${productId}`, { method: 'DELETE' });
      showToast(res.message);
      setEditingProduct(null);
      loadStock();
    } catch (err) {
      alert(err.message);
    } finally {
      setLoading(false);
    }
  };

  const loadSuppliers = async () => {
    try {
      const data = await apiRequest('/inventory/suppliers');
      setSuppliers(data);
    } catch (e) {}
  };

  const loadSupplierSheet = async (id) => {
    try {
      const data = await apiRequest(`/inventory/suppliers/${id}/sheet`);
      setSupplierSheet(data);
    } catch (e) {}
  };

  const loadPriceAlerts = async () => {
    if (user?.role !== 'owner') return;
    try {
      const data = await apiRequest('/inventory/price-alerts');
      setPriceAlerts(data);
    } catch (e) {}
  };

  const handlePriceAlertAction = async (alertId, approve) => {
    try {
      await apiRequest(`/inventory/price-alerts/${alertId}/action`, {
        method: 'POST',
        body: JSON.stringify({ approve }),
      });
      showToast(approve ? 'New price applied' : 'Kept current price');
      loadPriceAlerts();
    } catch (e) {}
  };

  const loadNeedsAttention = async () => {
    try {
      const data = await apiRequest('/inventory/needs-attention');
      setNeedsAttention(data);
    } catch (e) {}
  };

  const loadDashboardStats = async () => {
    if (user?.role !== 'owner') return;
    try {
      const data = await apiRequest('/inventory/dashboard-stats');
      setDashboardStats(data);
    } catch (e) {}
  };

  // OCR Upload handler
  const handleOcrUpload = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setLoading(true);
    const formData = new FormData();
    formData.append('file', file);
    try {
      const ocrRes = await apiRequest('/ocr/scan', {
        method: 'POST',
        body: formData,
        isFormData: true,
      });
      setSpokenText(ocrRes.ocr_text);
      handleTranslateAndParse(ocrRes.ocr_text);
      setActiveTab('voice');
    } catch (e) {
      alert(e.message);
    } finally {
      setLoading(false);
    }
  };

  // Effect on Tab change
  useEffect(() => {
    if (!token) return;
    if (activeTab === 'stock') loadStock();
    if (activeTab === 'supplier') {
      loadSuppliers();
      if (selectedSupplierId) loadSupplierSheet(selectedSupplierId);
    }
    if (activeTab === 'alerts') loadPriceAlerts();
    if (activeTab === 'attention') loadNeedsAttention();
    if (activeTab === 'dashboard') loadDashboardStats();
  }, [activeTab, stockFilter, selectedSupplierId]);

  // LOGIN SCREEN
  if (!token) {
    return (
      <div className="min-h-screen bg-slate-900 flex items-center justify-center p-4">
        <div className="w-full max-w-md bg-white rounded-3xl p-8 shadow-2xl space-y-6">
          <div className="text-center">
            <h1 className="text-3xl font-extrabold text-orange-600 tracking-tight">VoiceStock</h1>
            <p className="text-slate-600 text-sm mt-1">Kirana Inventory on Voice (1 Confirmation Rule)</p>
          </div>

          <div className="space-y-4">
            <button
              onClick={() => handleLogin('owner@voicestock.in', 'owner123')}
              className="w-full tap-btn bg-orange-600 text-white hover:bg-orange-700 shadow-lg shadow-orange-600/30"
            >
              Sign in as Ramesh (Owner)
            </button>
            <button
              onClick={() => handleLogin('staff@voicestock.in', 'staff123')}
              className="w-full tap-btn bg-slate-100 text-slate-800 hover:bg-slate-200 border border-slate-300"
            >
              Sign in as Karthik (Staff)
            </button>
          </div>

          <div className="text-center text-xs text-slate-600">
            India Runs on Voice &bull; AI Powered Live Dynamic Pipeline
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-100 flex flex-col font-sans pb-24 md:pb-6">
      {/* Toast Notification Banner (Spoken Speech Audio) */}
      {toastMessage && (
        <div className="fixed top-4 left-1/2 -translate-x-1/2 z-50 bg-slate-900 text-white px-6 py-3 rounded-2xl shadow-xl flex items-center gap-3 border border-orange-500 animate-bounce">
          <Volume2 className="w-5 h-5 text-orange-400" />
          <span className="font-semibold text-lg">{toastMessage}</span>
        </div>
      )}

      {/* Language Modal (First Use Preference) */}
      {showLangModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/80 flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-md w-full p-6 text-center space-y-4 shadow-2xl">
            <h2 className="text-2xl font-bold text-slate-900">Choose preferred language</h2>
            <p className="text-sm text-slate-600">We remember this once for simple voice confirmations.</p>
            <div className="grid grid-cols-2 gap-3 pt-2">
              <button onClick={() => handleSetLanguage('ta')} className="tap-btn bg-orange-50 hover:bg-orange-100 border border-orange-300 text-orange-950">தமிழ் (Tamil)</button>
              <button onClick={() => handleSetLanguage('hi')} className="tap-btn bg-orange-50 hover:bg-orange-100 border border-orange-300 text-orange-950">हिंदी (Hindi)</button>
              <button onClick={() => handleSetLanguage('tanglish')} className="tap-btn bg-slate-50 hover:bg-slate-100 border text-slate-900">Tanglish</button>
              <button onClick={() => handleSetLanguage('hinglish')} className="tap-btn bg-slate-50 hover:bg-slate-100 border text-slate-900">Hinglish</button>
            </div>
            <button onClick={() => handleSetLanguage('en')} className="w-full tap-btn bg-slate-800 text-white mt-2">English</button>
          </div>
        </div>
      )}

      {/* Top Navbar */}
      <header className="bg-white border-b px-4 py-3 flex items-center justify-between sticky top-0 z-40">
        <div className="flex items-center gap-2">
          <span className="text-2xl font-black text-orange-600">VoiceStock</span>
          <span className="text-xs bg-orange-100 text-orange-800 font-bold px-2 py-0.5 rounded-full uppercase">
            {user?.role}
          </span>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm font-medium text-slate-600 hidden sm:inline">{user?.name}</span>
          <button onClick={handleLogout} className="text-xs font-semibold text-slate-600 hover:text-red-600 px-2 py-1">
            Logout
          </button>
        </div>
      </header>

      {/* Main Responsive Body */}
      <main className="flex-1 max-w-4xl w-full mx-auto p-4 space-y-4">

        {/* 60s Undo Floating Banner */}
        {lastUndoData && (
          <div className="bg-emerald-950 text-white p-4 rounded-2xl flex items-center justify-between shadow-lg">
            <div>
              <p className="font-bold text-base">{lastUndoData.summary}</p>
              <p className="text-xs text-emerald-300">Undo available for {undoTimer}s</p>
            </div>
            <button
              onClick={handleUndo}
              className="tap-btn bg-emerald-600 hover:bg-emerald-500 text-white min-h-[44px] py-1 px-4 text-sm"
            >
              <Undo2 className="w-4 h-4" /> Undo
            </button>
          </div>
        )}

        {/* --- TAB 1: VOICE HOME (Default) --- */}
        {activeTab === 'voice' && (
          <div className="space-y-4">
            {/* Step 1 Capture: Large auto-focused text area */}
            <div className="bg-white rounded-3xl p-5 shadow-sm border border-slate-200 space-y-3">
              <div className="flex items-center justify-between">
                <label className="text-sm font-bold text-slate-700 flex items-center gap-2">
                  <Volume2 className="w-4 h-4 text-orange-600" />
                  Speak or type (Wispr Flow / Speech)
                </label>
                <button
                  onClick={toggleMic}
                  className={`tap-btn min-h-[48px] px-4 py-2 ${
                    isListening ? 'bg-red-600 text-white animate-pulse' : 'bg-orange-600 text-white'
                  }`}
                >
                  {isListening ? <MicOff className="w-5 h-5" /> : <Mic className="w-5 h-5" />}
                  <span>{isListening ? 'Listening...' : 'Mic'}</span>
                </button>
              </div>

              {/* Show original in grey above if translated */}
              {translation && (
                <div className="text-xs text-slate-600 bg-slate-50 p-2.5 rounded-xl border border-dashed border-slate-300 flex items-center justify-between">
                  <div>
                    <span className="font-bold text-slate-700 uppercase">{translation.detected_language}: </span>
                    <span className="font-medium text-slate-800">EN: {translation.english_text}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setTranslation(null);
                      setMatchedCard(null);
                      setSpokenText('');
                    }}
                    className="text-slate-400 hover:text-slate-600 font-bold ml-2 px-2 py-0.5 rounded text-[11px]"
                  >
                    Clear
                  </button>
                </div>
              )}

              <textarea
                ref={inputRef}
                rows={3}
                value={spokenText}
                onChange={(e) => {
                  const val = e.target.value;
                  setSpokenText(val);
                  setTranslation(null);
                  setMatchedCard(null);
                  resetAutoTrigger(val);
                }}
                placeholder="e.g. 2 கிலோ துவரம் பருப்பு வித்தாச்சு OR Murugan Traders 50 kg rice at 52..."
                className="w-full p-4 rounded-2xl bg-slate-50 border border-slate-300 text-slate-900 text-lg font-medium focus:ring-2 focus:ring-orange-500 focus:outline-none resize-none"
              />

              <div className="flex items-center justify-between pt-1">
                <span className="text-xs text-slate-600">Auto-triggers in 1.5s on speech/typing pause</span>
                <button
                  disabled={loading}
                  onClick={() => {
                    const text = (inputRef.current ? inputRef.current.value : spokenText) || spokenText;
                    if (typingTimerRef.current) clearTimeout(typingTimerRef.current);
                    handleTranslateAndParse(text);
                  }}
                  className="tap-btn bg-slate-900 text-white hover:bg-slate-800 text-sm min-h-[44px] px-5"
                >
                  {loading ? 'Processing...' : 'Send'}
                </button>
              </div>
            </div>

            {/* --- CONFIRMATION CARDS (Tier A, B, C) --- */}
            {matchedCard && (
              <div className="bg-white rounded-3xl p-6 shadow-xl border-2 border-orange-500 space-y-4">

                {/* TIER A: Loose Stock (Sold / Add) -> Under 8 words + Big OK button */}
                {matchedCard.tier === 'A' && (
                  <div className="space-y-4 text-center">
                    <span className={`text-xs font-bold px-3 py-1 rounded-full uppercase ${matchedCard.intent === 'LOOSE_STOCK_SOLD' ? 'bg-amber-100 text-amber-900' : 'bg-emerald-100 text-emerald-900'}`}>
                      {matchedCard.intent === 'LOOSE_STOCK_SOLD' ? 'Stock Out / Remove Stock' : 'Confirm Stock Change'}
                    </span>

                    {/* Line 1 Large */}
                    <h2 className="text-3xl font-extrabold text-slate-900">
                      {matchedCard.summary_prompt}
                    </h2>

                    {/* Line 2 Small Stock Projection */}
                    {matchedCard.lines[0] && (
                      <p className="text-slate-600 font-semibold text-lg">
                        Stock: {matchedCard.lines[0].current_stock_display} {matchedCard.lines[0].unit} &rarr;{' '}
                        <span className="text-orange-600 font-bold">{matchedCard.lines[0].projected_stock_display} {matchedCard.lines[0].unit}</span>
                      </p>
                    )}

                    {/* Original in grey */}
                    <p className="text-sm text-slate-600 italic">
                      "{matchedCard.lines[0]?.raw_text}"
                    </p>

                    {/* Big OK button + Cancel link */}
                    <div className="space-y-2 pt-2">
                      <button
                        onClick={() => handleConfirmCard(1)}
                        className="w-full tap-btn bg-emerald-600 hover:bg-emerald-700 text-white text-2xl font-black shadow-lg shadow-emerald-600/30"
                      >
                        OK / சரி / हाँ
                      </button>
                      <button
                        onClick={() => {
                          setMatchedCard(null);
                          setTranslation(null);
                          setSpokenText('');
                        }}
                        className="text-sm font-semibold text-slate-600 hover:text-slate-800"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {/* TIER B: Wholesale Bills (All Green) -> 1 Big SAVE Button */}
                {matchedCard.tier === 'B' && (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold bg-blue-100 text-blue-900 px-3 py-1 rounded-full uppercase">
                        Wholesale Stock In
                      </span>
                      <span className="text-xs text-slate-600">Supplier: <strong className="text-slate-900">{matchedCard.vendor_name || 'Murugan Traders'}</strong></span>
                    </div>

                    <div className="divide-y divide-slate-100">
                      {matchedCard.lines.map((l, idx) => (
                        <div key={idx} className="py-2.5 flex items-center justify-between">
                          <div>
                            <span className="font-bold text-slate-800 text-base">{l.item_name}</span>
                            <span className="text-xs text-slate-600 block">
                              {l.quantity} {l.unit} @ Rs {l.unit_cost_inr}
                            </span>
                          </div>
                          <div className="text-right">
                            <span className="font-bold text-slate-900 text-base">Rs {l.line_total_inr}</span>
                            {l.check_bill && (
                              <span className="text-[10px] bg-amber-100 text-amber-800 font-bold px-1.5 py-0.5 rounded ml-2">
                                Check Bill
                              </span>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="border-t pt-3 flex items-center justify-between text-lg font-bold">
                      <span>Total Bill Amount:</span>
                      <span className="text-2xl font-black text-slate-900">Rs {matchedCard.bill_total_inr}</span>
                    </div>

                    <div className="space-y-2">
                      <button
                        onClick={() => handleConfirmCard(1)}
                        className="w-full tap-btn bg-orange-600 hover:bg-orange-700 text-white text-2xl font-black shadow-lg shadow-orange-600/30"
                      >
                        SAVE / சேமி / सेव
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setMatchedCard(null);
                          setTranslation(null);
                          setSpokenText('');
                        }}
                        className="w-full text-center text-sm font-semibold text-slate-500 hover:text-slate-800 py-1"
                      >
                        Cancel / ரத்து
                      </button>
                    </div>
                  </div>
                )}

                {/* TIER C: Yellow Unclear Line -> Ask only once */}
                {matchedCard.tier === 'C' && (
                  <div className="space-y-4 text-center">
                    <span className="text-xs font-bold bg-amber-100 text-amber-900 px-3 py-1 rounded-full uppercase">
                      Unclear Product Name
                    </span>

                    <h2 className="text-2xl font-extrabold text-slate-900">
                      {matchedCard.lines[0]?.item_name}?
                    </h2>
                    <p className="text-xs text-slate-600">
                      Confirm once, VoiceStock will remember as an alias forever.
                    </p>

                    <div className="grid grid-cols-2 gap-3 pt-2">
                      <button
                        onClick={() => {
                          const updated = { ...matchedCard };
                          updated.lines[0].confidence = 'green';
                          updated.lines[0].save_as_alias = true;
                          setMatchedCard({ ...updated, tier: 'B' });
                        }}
                        className="tap-btn bg-emerald-600 hover:bg-emerald-700 text-white text-xl font-bold"
                      >
                        YES
                      </button>
                      <button
                        onClick={() => {
                          const updated = { ...matchedCard };
                          updated.tier = 'B';
                          updated.lines[0].create_temp_item = true;
                          setMatchedCard(updated);
                        }}
                        className="tap-btn bg-slate-200 hover:bg-slate-300 text-slate-800 text-lg font-bold"
                      >
                        OTHER (New)
                      </button>
                    </div>
                  </div>
                )}

                {/* TIER QUERY: Supplier Suggested Reorder List */}
                {(matchedCard.tier === 'QUERY' || matchedCard.intent === 'SUPPLIER_QUERY') && (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold bg-amber-100 text-amber-900 px-3 py-1 rounded-full uppercase">
                        Suggested Reorder List
                      </span>
                      <span className="text-xs text-slate-600">
                        Supplier: <strong className="text-slate-900">{matchedCard.vendor_name || 'Murugan Traders'}</strong>
                      </span>
                    </div>

                    <h3 className="text-xl font-black text-slate-900">
                      📦 {matchedCard.vendor_name || 'Supplier'} Reorder Suggestions
                    </h3>

                    {matchedCard.supplier_query_result?.items?.length > 0 ? (
                      <div className="divide-y divide-slate-100 max-h-72 overflow-y-auto pr-1">
                        {matchedCard.supplier_query_result.items.map((it, idx) => (
                          <div key={idx} className="py-2.5 flex items-center justify-between">
                            <div>
                              <div className="flex items-center gap-2">
                                <span className="font-bold text-sm text-slate-800">{it.name}</span>
                                {it.is_low && <span className="text-[10px] bg-red-100 text-red-800 font-bold px-1.5 py-0.5 rounded">Low Stock</span>}
                                {it.cost_changed && <span className="text-[10px] bg-amber-100 text-amber-800 font-bold px-1.5 py-0.5 rounded">Cost Changed</span>}
                              </div>
                              <span className="text-xs text-slate-600">
                                Stock: {it.current_stock} {it.unit} &bull; Target: {it.target_stock} {it.unit}
                              </span>
                            </div>
                            <div className="text-right">
                              <span className="text-xs text-slate-600 block">Suggested Reorder</span>
                              <span className="text-base font-black text-orange-600">
                                {it.suggested_reorder} {it.unit}
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-sm text-slate-600">All products are adequately stocked for this supplier.</p>
                    )}

                    <div className="flex gap-2 pt-2">
                      <button
                        onClick={async () => {
                          const items = (matchedCard.supplier_query_result?.items || []).filter(i => i.suggested_reorder > 0).map(i => ({
                            product_id: i.product_id,
                            name: i.name,
                            quantity: i.suggested_reorder,
                            unit: i.unit,
                          }));
                          if (!items.length) return alert('No low stock items needed right now');
                          const draft = await apiRequest('/inventory/draft-orders', {
                            method: 'POST',
                            body: JSON.stringify({
                              supplier_id: matchedCard.matched_supplier_id || matchedCard.supplier_query_result?.supplier_id,
                              items: items,
                            }),
                          });
                          alert(`Draft Order Created!\n\n${draft.share_text}`);
                        }}
                        className="flex-1 tap-btn bg-slate-900 hover:bg-slate-800 text-white text-sm font-bold"
                      >
                        Create & Export Draft Order
                      </button>
                      <button
                        onClick={() => {
                          setActiveTab('supplier');
                          if (matchedCard.matched_supplier_id) setSelectedSupplierId(matchedCard.matched_supplier_id);
                        }}
                        className="tap-btn bg-orange-100 hover:bg-orange-200 text-orange-900 text-sm font-bold px-4"
                      >
                        View in Suppliers Tab
                      </button>
                    </div>
                  </div>
                )}

              </div>
            )}

            {/* Quick Feature 5 Trigger: Invoice Scan Upload */}
            <div className="bg-white rounded-3xl p-4 shadow-sm border border-slate-200 flex items-center justify-between">
              <div>
                <h4 className="font-bold text-sm text-slate-800">Scan Printed Wholesale Invoice</h4>
                <p className="text-xs text-slate-600">OpenCV Preprocessing + Tesseract OCR</p>
              </div>
              <label className="tap-btn bg-slate-100 hover:bg-slate-200 text-slate-800 text-xs px-3 py-2 cursor-pointer border">
                Upload Bill
                <input type="file" accept="image/*" onChange={handleOcrUpload} className="hidden" />
              </label>
            </div>
          </div>
        )}

        {/* --- TAB 2: STOCK (Loose vs Packed) --- */}
        {activeTab === 'stock' && (
          <div className="space-y-3">
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <h2 className="text-xl font-extrabold text-slate-900">Store Inventory</h2>
                <span className="text-xs font-bold bg-slate-200 text-slate-800 px-2 py-0.5 rounded-full">
                  {stockList.length} items
                </span>
                <button
                  onClick={loadStock}
                  title="Refresh Stock"
                  className="p-1.5 text-slate-500 hover:text-orange-600 rounded-lg hover:bg-slate-100 transition"
                >
                  <RefreshCw className="w-4 h-4" />
                </button>
              </div>

              <button
                onClick={() => setShowAddProductModal(true)}
                className="tap-btn bg-orange-600 hover:bg-orange-700 text-white font-bold text-xs px-3.5 py-2 rounded-xl flex items-center justify-center gap-1.5 shadow-md shadow-orange-600/20"
              >
                <Plus className="w-4 h-4" /> Add New Stock Item
              </button>
            </div>

            {/* Search Bar & Filters */}
            <div className="flex flex-col sm:flex-row gap-2 items-stretch sm:items-center justify-between">
              <div className="relative flex-1">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Search stock by item name..."
                  value={stockSearchQuery}
                  onChange={(e) => setStockSearchQuery(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none bg-white"
                />
              </div>

              <div className="flex gap-1 bg-white p-1 rounded-2xl border text-xs font-semibold overflow-x-auto">
                {['all', 'loose', 'packed', 'low'].map((f) => (
                  <button
                    key={f}
                    onClick={() => setStockFilter(f)}
                    className={`px-3 py-1.5 rounded-xl uppercase whitespace-nowrap ${stockFilter === f ? 'bg-orange-600 text-white font-bold' : 'text-slate-600'}`}
                  >
                    {f}
                  </button>
                ))}
              </div>
            </div>

            {/* Products Grid */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {stockList
                .filter(p => !stockSearchQuery.trim() || p.name.toLowerCase().includes(stockSearchQuery.toLowerCase()))
                .map((p) => (
                <div key={p.id} className="bg-white p-4 rounded-2xl border border-slate-200 shadow-sm flex flex-col justify-between hover:border-orange-300 transition">
                  <div>
                    <div className="flex items-start justify-between">
                      <span className="font-bold text-base text-slate-900">{p.name}</span>
                      <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${p.is_loose ? 'bg-purple-100 text-purple-800' : 'bg-blue-100 text-blue-800'}`}>
                        {p.is_loose ? 'LOOSE' : 'PACKED'}
                      </span>
                    </div>
                    <span className="text-xs text-slate-600">{p.category} &bull; {p.size_or_variant}</span>
                  </div>

                  <div className="mt-3 pt-2 border-t space-y-2">
                    <div className="flex items-center justify-between">
                      <div>
                        <span className="text-xs text-slate-500 block">Current Stock</span>
                        <span className={`text-lg font-black ${p.is_low ? 'text-red-600' : 'text-slate-900'}`}>
                          {p.current_stock_display} {p.display_unit}
                        </span>
                      </div>
                      <div className="text-right">
                        <span className="text-xs text-slate-500 block">Sell Price</span>
                        <span className="text-sm font-bold text-slate-800">Rs {p.selling_price}</span>
                      </div>
                    </div>

                    <div className="pt-1 flex items-center justify-between">
                      <span className="text-[11px] text-slate-400">Cost: Rs {p.cost_price}</span>
                      <button
                        onClick={() => {
                          setEditingProduct(p);
                          setEditStockValue(p.current_stock_display);
                          setEditSellPrice(p.selling_price);
                          setEditCostPrice(p.cost_price);
                        }}
                        className="text-xs bg-slate-50 hover:bg-orange-50 hover:text-orange-600 text-slate-700 font-bold px-2.5 py-1 rounded-lg border border-slate-200 flex items-center gap-1 transition"
                      >
                        <Edit3 className="w-3.5 h-3.5" /> Adjust Stock
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            {/* Modal 1: Add New Product */}
            {showAddProductModal && (
              <div className="fixed inset-0 z-50 bg-slate-950/80 flex items-center justify-center p-4 overflow-y-auto">
                <div className="bg-white rounded-3xl max-w-lg w-full p-6 space-y-4 shadow-2xl my-8">
                  <div className="flex items-center justify-between border-b pb-3">
                    <h3 className="text-lg font-extrabold text-slate-900 flex items-center gap-2">
                      <Plus className="w-5 h-5 text-orange-600" /> Add New Stock Item
                    </h3>
                    <button onClick={() => setShowAddProductModal(false)} className="text-slate-400 hover:text-slate-700">
                      <X className="w-5 h-5" />
                    </button>
                  </div>

                  <form onSubmit={handleCreateProduct} className="space-y-3">
                    <div>
                      <label className="text-xs font-bold text-slate-700">Product Name *</label>
                      <input
                        required
                        type="text"
                        placeholder="e.g. Sunfeast Yippee Noodles, Saffola Gold Oil"
                        value={newProductForm.name}
                        onChange={(e) => setNewProductForm({ ...newProductForm, name: e.target.value })}
                        className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-bold text-slate-700">Category</label>
                        <select
                          value={newProductForm.category}
                          onChange={(e) => setNewProductForm({ ...newProductForm, category: e.target.value })}
                          className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                        >
                          <option value="Groceries">Groceries</option>
                          <option value="Pulses">Pulses & Dals</option>
                          <option value="Rice & Grains">Rice & Grains</option>
                          <option value="Oils & Ghee">Oils & Ghee</option>
                          <option value="Snacks & Biscuits">Snacks & Biscuits</option>
                          <option value="Beverages">Beverages</option>
                          <option value="Spices">Spices & Masala</option>
                          <option value="Personal Care">Personal Care</option>
                          <option value="Dairy & Bakery">Dairy & Bakery</option>
                        </select>
                      </div>

                      <div>
                        <label className="text-xs font-bold text-slate-700">Stock Type</label>
                        <select
                          value={newProductForm.is_loose ? 'loose' : 'packed'}
                          onChange={(e) => {
                            const isL = e.target.value === 'loose';
                            setNewProductForm({
                              ...newProductForm,
                              is_loose: isL,
                              display_unit: isL ? 'kg' : 'pcs'
                            });
                          }}
                          className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                        >
                          <option value="packed">Packed (Barcode/Unit)</option>
                          <option value="loose">Loose (Gram/Kilo/Litre)</option>
                        </select>
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-bold text-slate-700">Display Unit</label>
                        <select
                          value={newProductForm.display_unit}
                          onChange={(e) => setNewProductForm({ ...newProductForm, display_unit: e.target.value })}
                          className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                        >
                          <option value="pcs">pcs (Pieces/Packets)</option>
                          <option value="kg">kg (Kilograms)</option>
                          <option value="g">g (Grams)</option>
                          <option value="L">L (Litres)</option>
                          <option value="ml">ml (Millilitres)</option>
                        </select>
                      </div>

                      <div>
                        <label className="text-xs font-bold text-slate-700">Initial Stock Quantity</label>
                        <input
                          type="number"
                          step="0.01"
                          placeholder="e.g. 20"
                          value={newProductForm.is_loose ? newProductForm.loose_stock : newProductForm.packed_stock}
                          onChange={(e) => {
                            const val = e.target.value;
                            if (newProductForm.is_loose) {
                              setNewProductForm({ ...newProductForm, loose_stock: val });
                            } else {
                              setNewProductForm({ ...newProductForm, packed_stock: val });
                            }
                          }}
                          className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-bold text-slate-700">Cost Price (Rs)</label>
                        <input
                          type="number"
                          step="0.01"
                          placeholder="e.g. 15"
                          value={newProductForm.cost_price}
                          onChange={(e) => setNewProductForm({ ...newProductForm, cost_price: e.target.value })}
                          className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                        />
                      </div>

                      <div>
                        <label className="text-xs font-bold text-slate-700">Selling Price (Rs)</label>
                        <input
                          type="number"
                          step="0.01"
                          placeholder="e.g. 18"
                          value={newProductForm.selling_price}
                          onChange={(e) => setNewProductForm({ ...newProductForm, selling_price: e.target.value })}
                          className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                        />
                      </div>
                    </div>

                    <div className="pt-2 flex gap-2">
                      <button
                        type="button"
                        onClick={() => setShowAddProductModal(false)}
                        className="flex-1 tap-btn bg-slate-100 hover:bg-slate-200 text-slate-700 text-sm py-2.5 rounded-xl"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={loading}
                        className="flex-1 tap-btn bg-orange-600 hover:bg-orange-700 text-white font-bold text-sm py-2.5 rounded-xl shadow-lg shadow-orange-600/30"
                      >
                        {loading ? 'Adding...' : 'Save Product'}
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}

            {/* Modal 2: Adjust Stock Quantity & Details */}
            {editingProduct && (
              <div className="fixed inset-0 z-50 bg-slate-950/80 flex items-center justify-center p-4">
                <div className="bg-white rounded-3xl max-w-md w-full p-6 space-y-4 shadow-2xl">
                  <div className="flex items-center justify-between border-b pb-3">
                    <div>
                      <h3 className="text-base font-extrabold text-slate-900">{editingProduct.name}</h3>
                      <span className="text-xs text-slate-500">Adjust Stock & Prices</span>
                    </div>
                    <button onClick={() => setEditingProduct(null)} className="text-slate-400 hover:text-slate-700">
                      <X className="w-5 h-5" />
                    </button>
                  </div>

                  <form onSubmit={handleUpdateProductStock} className="space-y-3">
                    <div>
                      <label className="text-xs font-bold text-slate-700 block">
                        New Stock Quantity ({editingProduct.display_unit}) *
                      </label>
                      <input
                        required
                        type="number"
                        step="0.01"
                        value={editStockValue}
                        onChange={(e) => setEditStockValue(e.target.value)}
                        className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-lg font-bold text-slate-900 focus:ring-2 focus:ring-orange-500 focus:outline-none"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs font-bold text-slate-700">Selling Price (Rs)</label>
                        <input
                          type="number"
                          step="0.01"
                          value={editSellPrice}
                          onChange={(e) => setEditSellPrice(e.target.value)}
                          className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                        />
                      </div>

                      <div>
                        <label className="text-xs font-bold text-slate-700">Cost Price (Rs)</label>
                        <input
                          type="number"
                          step="0.01"
                          value={editCostPrice}
                          onChange={(e) => setEditCostPrice(e.target.value)}
                          className="w-full mt-1 p-2.5 rounded-xl border border-slate-300 text-sm focus:ring-2 focus:ring-orange-500 focus:outline-none"
                        />
                      </div>
                    </div>

                    <div className="pt-2 flex gap-2">
                      {user?.role === 'owner' && (
                        <button
                          type="button"
                          onClick={() => handleDeleteProduct(editingProduct.id, editingProduct.name)}
                          className="tap-btn bg-red-50 hover:bg-red-100 text-red-600 px-3 py-2.5 rounded-xl text-xs font-bold border border-red-200"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => setEditingProduct(null)}
                        className="flex-1 tap-btn bg-slate-100 hover:bg-slate-200 text-slate-700 text-sm py-2.5 rounded-xl"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={loading}
                        className="flex-1 tap-btn bg-orange-600 hover:bg-orange-700 text-white font-bold text-sm py-2.5 rounded-xl shadow-lg shadow-orange-600/30"
                      >
                        {loading ? 'Updating...' : 'Update Stock'}
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}
          </div>
        )}

        {/* --- TAB 3: SUPPLIER SHEET & ORDER DRAFT --- */}
        {activeTab === 'supplier' && (
          <div className="space-y-4">
            <h2 className="text-xl font-extrabold text-slate-900">Supplier Sheet & Reorders</h2>
            <div className="flex gap-2 overflow-x-auto pb-1">
              {suppliers.map(s => (
                <button
                  key={s.id}
                  onClick={() => { setSelectedSupplierId(s.id); loadSupplierSheet(s.id); }}
                  className={`px-4 py-2 rounded-2xl text-sm font-bold whitespace-nowrap border ${
                    selectedSupplierId === s.id ? 'bg-orange-600 text-white' : 'bg-white text-slate-800'
                  }`}
                >
                  {s.name}
                </button>
              ))}
            </div>

            {supplierSheet && (
              <div className="bg-white rounded-3xl p-5 border shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="font-bold text-lg text-slate-900">{supplierSheet.supplier_name}</h3>
                  <span className="text-xs text-slate-600">{supplierSheet.phone}</span>
                </div>

                <div className="divide-y divide-slate-100">
                  {supplierSheet.items.map((it, idx) => (
                    <div key={idx} className="py-2.5 flex items-center justify-between">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-sm text-slate-800">{it.name}</span>
                          {it.is_low && <span className="text-[10px] bg-red-100 text-red-800 font-bold px-1.5 py-0.5 rounded">Low Stock</span>}
                          {it.cost_changed && <span className="text-[10px] bg-amber-100 text-amber-800 font-bold px-1.5 py-0.5 rounded">Cost Changed</span>}
                        </div>
                        <span className="text-xs text-slate-600">Stock: {it.current_stock} {it.unit} &bull; Last Cost: Rs {it.last_cost}</span>
                      </div>
                      <div className="text-right">
                        <span className="text-xs text-slate-600 block">Suggested Reorder</span>
                        <span className="text-base font-black text-orange-600">{it.suggested_reorder} {it.unit}</span>
                      </div>
                    </div>
                  ))}
                </div>

                <button
                  onClick={async () => {
                    const toOrder = supplierSheet.items.filter(i => i.suggested_reorder > 0).map(i => ({
                      product_id: i.product_id,
                      name: i.name,
                      quantity: i.suggested_reorder,
                      unit: i.unit,
                    }));
                    if (!toOrder.length) return alert('No low stock items needed right now');
                    const draft = await apiRequest('/inventory/draft-orders', {
                      method: 'POST',
                      body: JSON.stringify({
                        supplier_id: supplierSheet.supplier_id,
                        items: toOrder,
                      }),
                    });
                    alert(`Draft Order Created!\n\n${draft.share_text}`);
                  }}
                  className="w-full tap-btn bg-slate-900 hover:bg-slate-800 text-white text-base font-bold"
                >
                  Create & Export Draft Order
                </button>
              </div>
            )}
          </div>
        )}

        {/* --- TAB 4: PROFIT PROTECTOR ALERTS (Owner Only) --- */}
        {activeTab === 'alerts' && (
          <div className="space-y-3">
            <h2 className="text-xl font-extrabold text-slate-900">Profit Protector Alerts</h2>
            {priceAlerts.length === 0 ? (
              <div className="bg-white rounded-3xl p-8 text-center text-slate-600 border">
                No wholesale cost increases pending approval. Margins protected!
              </div>
            ) : (
              priceAlerts.map(alert => (
                <div key={alert.id} className="bg-white rounded-3xl p-5 border-2 border-orange-400 shadow-md space-y-3">
                  <span className="text-xs font-bold bg-orange-100 text-orange-900 px-3 py-1 rounded-full uppercase">
                    Wholesale Cost Increased
                  </span>
                  <h3 className="text-2xl font-black text-slate-900">{alert.prompt}</h3>
                  <div className="flex gap-4 text-sm text-slate-600">
                    <span>Old Cost: Rs {alert.old_cost} &rarr; <strong>New: Rs {alert.new_cost}</strong></span>
                    <span>Old Price: Rs {alert.old_selling_price}</span>
                  </div>
                  <div className="grid grid-cols-2 gap-3 pt-2">
                    <button
                      onClick={() => handlePriceAlertAction(alert.id, true)}
                      className="tap-btn bg-emerald-600 text-white font-bold text-lg"
                    >
                      YES / சரி
                    </button>
                    <button
                      onClick={() => handlePriceAlertAction(alert.id, false)}
                      className="tap-btn bg-slate-200 text-slate-800 font-bold text-lg"
                    >
                      NO / வேண்டாம்
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {/* --- TAB 5: NEEDS ATTENTION LIST --- */}
        {activeTab === 'attention' && (
          <div className="space-y-3">
            <h2 className="text-xl font-extrabold text-slate-900">Needs Attention</h2>
            {needsAttention.length === 0 ? (
              <div className="bg-white rounded-3xl p-8 text-center text-slate-600 border">
                All entries confirmed. No items need attention!
              </div>
            ) : (
              needsAttention.map((item, idx) => (
                <div key={idx} className="bg-white rounded-2xl p-4 border flex items-center justify-between">
                  <div>
                    <span className="text-[10px] font-bold bg-slate-100 text-slate-800 px-2 py-0.5 rounded-full uppercase mr-2">
                      {item.badge}
                    </span>
                    <h4 className="font-bold text-sm text-slate-900 mt-1">{item.title}</h4>
                    <p className="text-xs text-slate-600">{item.details}</p>
                  </div>
                  <button
                    onClick={() => {
                      if (item.type === 'PRICE_ALERTS') setActiveTab('alerts');
                      else setActiveTab('voice');
                    }}
                    className="tap-btn bg-slate-100 hover:bg-slate-200 text-slate-900 text-xs min-h-[40px] px-3 font-bold"
                  >
                    {item.action_label}
                  </button>
                </div>
              ))
            )}
          </div>
        )}

        {/* --- TAB 6: OWNER DASHBOARD --- */}
        {activeTab === 'dashboard' && user?.role === 'owner' && (
          <div className="space-y-4">
            <h2 className="text-xl font-extrabold text-slate-900">Owner Dashboard</h2>
            {dashboardStats && (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                <div className="bg-white p-5 rounded-3xl border shadow-sm">
                  <span className="text-xs font-semibold text-slate-600 block">Avg Taps Per Entry</span>
                  <span className="text-3xl font-black text-orange-600">{dashboardStats.avg_taps_per_entry}</span>
                  <span className="text-[11px] text-slate-600 block mt-1">Target: ~1 tap confirmation</span>
                </div>
                <div className="bg-white p-5 rounded-3xl border shadow-sm">
                  <span className="text-xs font-semibold text-slate-600 block">Total Voice Entries</span>
                  <span className="text-3xl font-black text-slate-900">{dashboardStats.total_voice_entries}</span>
                </div>
                <div className="bg-white p-5 rounded-3xl border shadow-sm">
                  <span className="text-xs font-semibold text-slate-600 block">Low Stock Items</span>
                  <span className="text-3xl font-black text-red-600">{dashboardStats.low_stock_count}</span>
                </div>
                <div className="bg-white p-5 rounded-3xl border shadow-sm">
                  <span className="text-xs font-semibold text-slate-600 block">Price Increase Alerts</span>
                  <span className="text-3xl font-black text-amber-600">{dashboardStats.price_alerts_count}</span>
                </div>
                <div className="bg-white p-5 rounded-3xl border shadow-sm">
                  <span className="text-xs font-semibold text-slate-600 block">Unnamed Temp Items</span>
                  <span className="text-3xl font-black text-blue-600">{dashboardStats.unnamed_items_count}</span>
                </div>
              </div>
            )}
          </div>
        )}

      </main>

      {/* Bottom Large Touch Navigation Bar (Responsive Phone & Laptop) */}
      <nav className="fixed bottom-0 left-0 right-0 bg-white border-t py-2 px-3 z-40 flex items-center justify-around shadow-lg">
        <button
          onClick={() => setActiveTab('voice')}
          className={`flex flex-col items-center gap-1 min-w-[56px] py-1 ${activeTab === 'voice' ? 'text-orange-600 font-bold' : 'text-slate-600'}`}
        >
          <Mic className="w-6 h-6" />
          <span className="text-xs">Voice</span>
        </button>

        <button
          onClick={() => setActiveTab('stock')}
          className={`flex flex-col items-center gap-1 min-w-[56px] py-1 ${activeTab === 'stock' ? 'text-orange-600 font-bold' : 'text-slate-600'}`}
        >
          <Package className="w-6 h-6" />
          <span className="text-xs">Stock</span>
        </button>

        <button
          onClick={() => setActiveTab('supplier')}
          className={`flex flex-col items-center gap-1 min-w-[56px] py-1 ${activeTab === 'supplier' ? 'text-orange-600 font-bold' : 'text-slate-600'}`}
        >
          <Store className="w-6 h-6" />
          <span className="text-xs">Suppliers</span>
        </button>

        {user?.role === 'owner' && (
          <button
            onClick={() => setActiveTab('alerts')}
            className={`flex flex-col items-center gap-1 min-w-[56px] py-1 relative ${activeTab === 'alerts' ? 'text-orange-600 font-bold' : 'text-slate-600'}`}
          >
            <Bell className="w-6 h-6" />
            <span className="text-xs">Alerts</span>
            {priceAlerts.length > 0 && (
              <span className="absolute top-0 right-3 w-2.5 h-2.5 bg-orange-600 rounded-full animate-ping" />
            )}
          </button>
        )}

        <button
          onClick={() => setActiveTab('attention')}
          className={`flex flex-col items-center gap-1 min-w-[56px] py-1 ${activeTab === 'attention' ? 'text-orange-600 font-bold' : 'text-slate-600'}`}
        >
          <AlertTriangle className="w-6 h-6" />
          <span className="text-xs">Attention</span>
        </button>

        {user?.role === 'owner' && (
          <button
            onClick={() => setActiveTab('dashboard')}
            className={`flex flex-col items-center gap-1 min-w-[56px] py-1 ${activeTab === 'dashboard' ? 'text-orange-600 font-bold' : 'text-slate-600'}`}
          >
            <TrendingUp className="w-6 h-6" />
            <span className="text-xs">Dashboard</span>
          </button>
        )}
      </nav>
    </div>
  );
}
