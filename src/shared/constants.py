# Authentication
CREATE_TENANT = "/v1/sandbox/tenants"

# NDR
GET_NDR = "/v1/ndr"
GET_NDR_OPEN = "/v1/ndr?" #/v1/ndr?status=open&page=1&per_page=50
GET_NDR_CLOSED = "/v1/ndr?" #/v1/ndr?status=closed&page=1&per_page=50
GET_NDR_BY_AWB = "/v1/ndr?" # /v1/ndr?awb={awb}


# Shipments
GET_SHIPMENT = "/v1/shipments/" #/v1/shipments/{awb}
REATTEMPT_SHIPMENT = "/v1/shipments/" #/v1/shipments/{awb}/reattempt
UPDATE_SHIPMENT_ADDRESS = "/v1/shipments/" #/v1/shipments/{awb}/address
UPDATE_PAYMENT_MODE = "/v1/shipments/" #/v1/shipments/{awb}/payment-mode
REQUEST_RTO = "/v1/shipments/" #/v1/shipments/{awb}/rto
OPT_OUT_SHIPMENT = "/v1/shipments/" #/v1/shipments/{awb}/opt-out


# Pincode
GET_PINCODE_SERVICEABILITY = "/v1/pincodes/" #"v1/pincodes/{pincodes}"


# Webhooks
REGISTER_WEBHOOK = "/v1/webhooks"


# Sandbox
CREATE_SANDBOX_NDR = "/v1/sandbox/ndr"


# Request configuration
MAX_REQUESTS_PER_MINUTE = 30
RETRY_AFTER_STATUS_CODE = 429
RETRYABLE_STATUS_CODES = (500, 502, 503, 504)


# Reattempt configuration
REATTEMPT_DATE_RANGE_DAYS = 3
REATTEMPT_ALLOWED_SLOTS = ("morning", "afternoon", "evening")
