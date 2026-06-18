package main

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"log"
	"math"
	"math/rand"
	"net/http"
	"os"
	"os/signal"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

// ---------------------------------------------------------------------------
// Event types
// ---------------------------------------------------------------------------

type Event struct {
	Type      string          `json:"type"`
	Data      json.RawMessage `json:"data"`
	Timestamp time.Time       `json:"timestamp"`
}

type PurchaseData struct {
	OrderID    string  `json:"order_id"`
	CustomerID string  `json:"customer_id"`
	ProductID  string  `json:"product_id"`
	Amount     float64 `json:"amount"`
	Timestamp  string  `json:"timestamp"`
}

type ClickData struct {
	SessionID string `json:"session_id"`
	UserID    string `json:"user_id"`
	PageURL   string `json:"page_url"`
	Referrer  string `json:"referrer"`
	Timestamp string `json:"timestamp"`
}

type WebEventData struct {
	EventID   string `json:"event_id"`
	EventType string `json:"event_type"`
	Page      string `json:"page"`
	Device    string `json:"device"`
	Browser   string `json:"browser"`
	Timestamp string `json:"timestamp"`
}

type TransactionData struct {
	TransactionID string  `json:"transaction_id"`
	AccountID     string  `json:"account_id"`
	Amount        float64 `json:"amount"`
	Type          string  `json:"type"`
	Timestamp     string  `json:"timestamp"`
}

// ---------------------------------------------------------------------------
// Pub/Sub message envelope
// ---------------------------------------------------------------------------

type PubSubMessage struct {
	Data        string            `json:"data"`
	Attributes  map[string]string `json:"attributes,omitempty"`
}

type PublishRequest struct {
	Messages []PubSubMessage `json:"messages"`
}

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------

type Config struct {
	PubSubEndpoint    string
	ProjectID         string
	TopicID           string
	PurchasesPerSec   int
	ClicksPerSec      int
	WebEventsPerSec   int
	TransactionsPerSec int
	SimDuration       time.Duration
	BurstEnabled      bool
}

func loadConfig() Config {
	return Config{
		PubSubEndpoint:     getEnv("PUBSUB_ENDPOINT", "http://localhost:8085"),
		ProjectID:          getEnv("PROJECT_ID", "dev-project"),
		TopicID:            getEnv("TOPIC_ID", "transactions"),
		PurchasesPerSec:    getEnvInt("PURCHASES_PER_SEC", 5),
		ClicksPerSec:       getEnvInt("CLICKS_PER_SEC", 50),
		WebEventsPerSec:    getEnvInt("WEB_EVENTS_PER_SEC", 100),
		TransactionsPerSec: getEnvInt("TRANSACTIONS_PER_SEC", 10),
		BurstEnabled:       getEnvBool("BURST_ENABLED", true),
	}
}

func getEnv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func getEnvInt(key string, fallback int) int {
	if v := os.Getenv(key); v != "" {
		var i int
		if _, err := fmt.Sscanf(v, "%d", &i); err == nil {
			return i
		}
	}
	return fallback
}

func getEnvBool(key string, fallback bool) bool {
	if v := os.Getenv(key); v != "" {
		return v == "true" || v == "1" || v == "yes"
	}
	return fallback
}

// ---------------------------------------------------------------------------
// Generators
// ---------------------------------------------------------------------------

var (
	products     = []string{"PROD-001", "PROD-002", "PROD-003", "PROD-004", "PROD-005"}
	customers    = []string{"CUST-1001", "CUST-1002", "CUST-1003", "CUST-1004", "CUST-1005"}
	pages        = []string{"/home", "/products", "/checkout", "/cart", "/search", "/account", "/support"}
	devices      = []string{"desktop", "mobile", "tablet"}
	browsers     = []string{"Chrome", "Firefox", "Safari", "Edge"}
	referrers    = []string{"google.com", "facebook.com", "twitter.com", "direct", "email"}
	txTypes      = []string{"deposit", "withdrawal", "transfer", "payment"}
	eventTypes   = []string{"page_view", "button_click", "form_submit", "scroll", "error"}
	userSessions = make(map[string]string) // userID -> sessionID
	orderCounter int64
	eventCounter int64
	txCounter    int64
	mu           sync.Mutex
)

func nowISO() string {
	return time.Now().UTC().Format(time.RFC3339Nano)
}

func pick(items []string) string {
	return items[rand.Intn(len(items))]
}

func makePurchaseData() PurchaseData {
	id := int(atomic.AddInt64(&orderCounter, 1))
	amount := math.Round((20.0+rand.Float64()*480.0)*100) / 100
	return PurchaseData{
		OrderID:    fmt.Sprintf("ORD-%06d", id),
		CustomerID: pick(customers),
		ProductID:  pick(products),
		Amount:     amount,
		Timestamp:  nowISO(),
	}
}

func makeClickData() ClickData {
	userID := fmt.Sprintf("USER-%04d", rand.Intn(500)+1)
	sessionID := fmt.Sprintf("SESS-%06d", rand.Intn(999999))
	return ClickData{
		SessionID: sessionID,
		UserID:    userID,
		PageURL:   pick(pages),
		Referrer:  pick(referrers),
		Timestamp: nowISO(),
	}
}

func makeWebEventData() WebEventData {
	id := int(atomic.AddInt64(&eventCounter, 1))
	return WebEventData{
		EventID:   fmt.Sprintf("EVT-%08d", id),
		EventType: pick(eventTypes),
		Page:      pick(pages),
		Device:    pick(devices),
		Browser:   pick(browsers),
		Timestamp: nowISO(),
	}
}

func makeTransactionData() TransactionData {
	id := int(atomic.AddInt64(&txCounter, 1))
	amount := math.Round((10.0+rand.Float64()*9990.0)*100) / 100
	return TransactionData{
		TransactionID: fmt.Sprintf("TXN-%010d", id),
		AccountID:     fmt.Sprintf("ACCT-%06d", rand.Intn(9999)+1),
		Amount:        amount,
		Type:          pick(txTypes),
		Timestamp:     nowISO(),
	}
}

// ---------------------------------------------------------------------------
// Traffic shaping
// ---------------------------------------------------------------------------

// trafficMultiplier returns a factor [0.2–11.0] that mimics daily traffic
// patterns: low at night, peak during business hours, with an optional burst.
func trafficMultiplier(cfg Config) float64 {
	hour := time.Now().UTC().Hour()
	weekday := time.Now().UTC().Weekday()

	// Weekend base is lower
	base := 1.0
	if weekday == time.Saturday || weekday == time.Sunday {
		base = 0.4
	}

	// Daily pattern: peak 9am-5pm UTC, trough midnight-6am
	var daily float64
	switch {
	case hour >= 9 && hour < 12:
		daily = 1.8 // morning peak
	case hour >= 12 && hour < 14:
		daily = 1.5 // lunch dip
	case hour >= 14 && hour < 17:
		daily = 2.0 // afternoon peak
	case hour >= 17 && hour < 20:
		daily = 1.2 // evening
	case hour >= 20 || hour < 6:
		daily = 0.3 // night
	default:
		daily = 0.8 // early morning
	}

	return base * daily
}

// ---------------------------------------------------------------------------
// Publisher
// ---------------------------------------------------------------------------

type Publisher struct {
	client  *http.Client
	url     string
	totalSent atomic.Int64
	totalErr  atomic.Int64
}

func NewPublisher(endpoint, projectID, topicID string) *Publisher {
	return &Publisher{
		client: &http.Client{Timeout: 5 * time.Second},
		url:    fmt.Sprintf("%s/v1/projects/%s/topics/%s:publish", endpoint, projectID, topicID),
	}
}

// ensureTopic creates the topic if it doesn't exist (idempotent).
func (p *Publisher) ensureTopic(endpoint, projectID, topicID string) error {
	url := fmt.Sprintf("%s/v1/projects/%s/topics/%s", endpoint, projectID, topicID)
	body := `{"name":"projects/` + projectID + `/topics/` + topicID + `"}`
	req, err := http.NewRequest(http.MethodPut, url, bytes.NewBufferString(body))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := p.client.Do(req)
	if err != nil {
		return fmt.Errorf("create topic: %w", err)
	}
	resp.Body.Close()
	return nil
}

func (p *Publisher) Send(ctx context.Context, raw json.RawMessage) error {
	b64 := base64.StdEncoding.EncodeToString(raw)
	reqBody, _ := json.Marshal(PublishRequest{
		Messages: []PubSubMessage{{Data: b64}},
	})

	req, err := http.NewRequestWithContext(ctx, http.MethodPost, p.url, bytes.NewReader(reqBody))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")

	resp, err := p.client.Do(req)
	if err != nil {
		p.totalErr.Add(1)
		return err
	}
	defer resp.Body.Close()

	if resp.StatusCode >= 300 {
		p.totalErr.Add(1)
		return fmt.Errorf("pubsub API returned %d", resp.StatusCode)
	}

	p.totalSent.Add(1)
	return nil
}

func (p *Publisher) Stats() (sent, errs int64) {
	return p.totalSent.Load(), p.totalErr.Load()
}

// ---------------------------------------------------------------------------
// Producer goroutines
// ---------------------------------------------------------------------------

func produceLoop(ctx context.Context, cfg Config, pub *Publisher, name string, rate int, fn func() json.RawMessage, wg *sync.WaitGroup) {
	defer wg.Done()

	var ticker *time.Ticker
	if rate > 0 {
		ticker = time.NewTicker(time.Second / time.Duration(rate))
		defer ticker.Stop()
	} else {
		// rate=0 means no events of this type
		return
	}

	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}

		mult := trafficMultiplier(cfg)
		// Scale ticks: generate extra events when multiplier > 1, skip when < 1 (probabilistically)
		if rand.Float64() > mult {
			continue
		}

		data := fn()
		event := Event{Type: name, Data: data, Timestamp: time.Now().UTC()}
		raw, _ := json.Marshal(event)

		if err := pub.Send(ctx, raw); err != nil {
			log.Printf("[%s] publish error: %v", name, err)
		}
	}
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

func main() {
	rand.Seed(time.Now().UnixNano())

	cfg := loadConfig()
	log.Printf("Starting producer — %d purch/s, %d click/s, %d web/s, %d tx/s",
		cfg.PurchasesPerSec, cfg.ClicksPerSec, cfg.WebEventsPerSec, cfg.TransactionsPerSec)
	log.Printf("Publishing to %s/projects/%s/topics/%s", cfg.PubSubEndpoint, cfg.ProjectID, cfg.TopicID)

	pub := NewPublisher(cfg.PubSubEndpoint, cfg.ProjectID, cfg.TopicID)
	if err := pub.ensureTopic(cfg.PubSubEndpoint, cfg.ProjectID, cfg.TopicID); err != nil {
		log.Fatalf("Failed to ensure topic: %v", err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()

	// Signal handling
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)

	var wg sync.WaitGroup

	// Launch producers
	producers := []struct {
		name string
		rate int
		fn   func() json.RawMessage
	}{
		{"purchase", cfg.PurchasesPerSec, func() json.RawMessage { d, _ := json.Marshal(makePurchaseData()); return d }},
		{"click", cfg.ClicksPerSec, func() json.RawMessage { d, _ := json.Marshal(makeClickData()); return d }},
		{"web_event", cfg.WebEventsPerSec, func() json.RawMessage { d, _ := json.Marshal(makeWebEventData()); return d }},
		{"transaction", cfg.TransactionsPerSec, func() json.RawMessage { d, _ := json.Marshal(makeTransactionData()); return d }},
	}

	for _, p := range producers {
		wg.Add(1)
		go produceLoop(ctx, cfg, pub, p.name, p.rate, p.fn, &wg)
	}

	// Stats ticker
	go func() {
		t := time.NewTicker(30 * time.Second)
		defer t.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-t.C:
				sent, errs := pub.Stats()
				log.Printf("Stats — sent: %d, errors: %d", sent, errs)
			}
		}
	}()

	// Wait for signal
	sig := <-sigCh
	log.Printf("Received %v, shutting down gracefully...", sig)
	cancel()
	wg.Wait()

	sent, errs := pub.Stats()
	log.Printf("Shutdown complete — total sent: %d, errors: %d", sent, errs)
}
