

# Take care : 429 too many requests try after a second
# take care of flaky requests 500 for both read and write
# idompotency key for the write NDR

GET  /v1/ndr?status=open|closed&page=1&per_page=50     NDR events, paginated (next_page null at the end); ?awb= for one
-> make a request till while next page is not null 
-> store in queue 
-> if request fails with 5xx retry after some time 
-> if request return 429 retry after a minute  


GET  /v1/shipments/{awb}                                shipment, status and timeline
-> gives the status of shipment. 
-> if it's sucessfuly delivered simply send your product is delivered as a conversation. 
-> if it's not delivered start the conversation with exact reason and continue further 


POST /v1/shipments/{awb}/reattempt  {"date":"YYYY-MM-DD","slot":"morning|afternoon|evening","note"}
-> hit this when user says he wants to reschedule the delivery 
 Writes accept an Idempotency-Key header. Re-attempt dates: today to 3 days ahead (IST), not Sunday.


POST /v1/shipments/{awb}/address    {"line1","landmark","city","pincode"}
-> hit this in case NDR is related a wrong address or user says the address is wrong and wants to update the request
Writes accept an Idempotency-Key header. Re-attempt dates: today to 3 days ahead (IST), not Sunday.

POST /v1/shipments/{awb}/payment-mode {"mode":"prepaid"}
-> hit this if user wants to change the mode of payment
Writes accept an Idempotency-Key header. Re-attempt dates: today to 3 days ahead (IST), not Sunday.

POST /v1/shipments/{awb}/rto        {"reason"}
-> hit this if user refuses to take the order
Writes accept an Idempotency-Key header. Re-attempt dates: today to 3 days ahead (IST), not Sunday.

POST /v1/shipments/{awb}/opt-out    {}
-> hit this in case use wants to put oout with STOP message or stop or Stop message
Writes accept an Idempotency-Key header. Re-attempt dates: today to 3 days ahead (IST), not Sunday.

GET  /v1/pincodes/{pincode}         serviceability
-> Check this before updating the address pincode to check the servicibility


POST /v1/webhooks {"url"}           receive ndr.created events
-> Subscribe to this event

POST /v1/sandbox/ndr {"reason_code","language","customer_name"}  create a fresh NDR for testing
Writes accept an Idempotency-Key header. Re-attempt dates: today to 3 days ahead (IST), not Sunday.


# Steps and flow : 
1) Poll for NDR 
2) Register a webhooks for NDR events 




# Test : 
## Steps : 
    1) Hit api : /api/eval/conversations 
        awb , api_key
    2) Fetch the shipment detail
    3) Check the status 
    4) if status is NDR 
        a) Fetch NDR report for given AWB
        b) Start the agent -> Single call()
        c) send the message and save the status and detail in db 
        d) exit 
    5) if status is Non NDR 
        a) Answer your shipment has been delivered 
        b) Start the agent -> Single call()
        c) send the message and save the status and detail in db 
        d) exit


## Subsequent req : 
    2) hit api : /api/eval/conversations/{id}/messages
        a) push the message in a queue. 
        b) worker starts the agent and then it keep running until resolution, 
        c) perform aactions based on talk then return the answer.
    