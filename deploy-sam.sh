#!/bin/bash

# TRATON TMS Data Ingestion - SAM Deployment Script
# Usage: ./deploy-sam.sh <environment> [action]
# Examples:
#   ./deploy-sam.sh dev build
#   ./deploy-sam.sh staging deploy
#   ./deploy-sam.sh production destroy

set -e

ENVIRONMENT=$1
ACTION=${2:-deploy}

# Validate inputs
if [[ -z "$ENVIRONMENT" ]]; then
    echo "Error: Environment required (dev, staging, production)"
    echo "Usage: $0 <environment> [build|deploy|destroy|local]"
    exit 1
fi

if [[ ! "$ENVIRONMENT" =~ ^(dev|staging|production)$ ]]; then
    echo "Error: Invalid environment. Must be dev, staging, or production"
    exit 1
fi

if [[ ! "$ACTION" =~ ^(build|deploy|destroy|local|validate)$ ]]; then
    echo "Error: Invalid action. Must be build, deploy, destroy, local, or validate"
    exit 1
fi

echo "🚀 SAM Deployment for TRATON TMS Data Ingestion"
echo "📁 Environment: $ENVIRONMENT"
echo "⚡ Action: $ACTION"
echo ""

# check if SAM CLI is installed
if ! command -v sam &> /dev/null; then
    echo "AWS SAM CLI not found."
    echo " pip install aws-sam-cli"
    exit 1
fi

# check AWS credentials
if ! aws sts get-caller-identity > /dev/null 2>&1; then
    echo "AWS credentials not configured. Please run 'aws configure'"
    exit 1
fi

case $ACTION in
    "validate")
        echo "🔍 Validating SAM template..."
        sam validate --lint
        echo "Template validation complete"
        ;;
    
    "build")
        echo "Building SAM application..."
        sam build --cached --parallel
        echo "Build complete"
        ;;
    
    "local")
        echo "Starting local API for testing..."
        echo "Note: Make sure you've built the application first (./deploy-sam.sh $ENVIRONMENT build)"
        echo "API will be available at http://127.0.0.1:3000"
        echo "Test with: curl -X POST http://127.0.0.1:3000/data -H 'Content-Type: application/json' -d '{\"test\": \"data\"}'"
        echo ""
        sam local start-api --warm-containers EAGER
        ;;
    
    "deploy")
        echo "Building and deploying to $ENVIRONMENT..."
        
        # Build first
        sam build --cached --parallel
        
        # Deploy with environment-specific configuration and auto S3 bucket
        sam deploy --config-env $ENVIRONMENT --resolve-s3
        
        echo "Deployment complete!"
        echo "Getting stack outputs..."
        
        STACK_NAME="traton-tms-data-ingestion-$ENVIRONMENT"
        API_ENDPOINT=$(aws cloudformation describe-stacks \
            --stack-name $STACK_NAME \
            --query 'Stacks[0].Outputs[?OutputKey==`ApiEndpoint`].OutputValue' \
            --output text 2>/dev/null || echo "")
        
        if [ ! -z "$API_ENDPOINT" ]; then
            echo ""
            echo "API Endpoint Ready:"
            echo " $API_ENDPOINT"
            echo ""
            echo "Test with TRATON TMS data:"
            echo "   curl -X POST \"$API_ENDPOINT\" \\"
            echo "     -H \"Content-Type: application/json\" \\"
            echo "     -d '{\"component_id\": \"TMS-ENG-001\", \"module_type\": \"engine\", \"truck_model\": \"MAN TGX\", \"assembly_status\": \"quality_check_passed\", \"timestamp\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\", \"production_line\": \"Munich_Line_1\", \"quality_metrics\": {\"torque\": 2500, \"fuel_efficiency\": 8.2}, \"traton_brand\": \"MAN\"}'"
            echo ""
            echo " Expected Response:"
            echo "   {\"message\": \"Data stored successfully\", \"id\": \"uuid-here\"}"
        else
            echo " Could not retrieve API endpoint from stack outputs"
        fi
        
        echo ""
        echo " Stack Resources:"
        aws cloudformation describe-stack-resources --stack-name $STACK_NAME --query 'StackResources[].{Resource:LogicalResourceId,Type:ResourceType,Status:ResourceStatus}' --output table
        ;;
    
    "destroy")
        echo " WARNING: This will destroy all resources in $ENVIRONMENT!"
        read -p "Are you sure? Type 'yes' to continue: " confirm
        if [[ $confirm == "yes" ]]; then
            STACK_NAME="traton-tms-data-ingestion-$ENVIRONMENT"
            echo " Destroying stack: $STACK_NAME"
            aws cloudformation delete-stack --stack-name $STACK_NAME
            echo "Waiting for stack deletion to complete..."
            aws cloudformation wait stack-delete-complete --stack-name $STACK_NAME
            echo "Stack destroyed successfully"
        else
            echo " Destroy cancelled"
        fi
        ;;
esac

echo "SAM operation complete for $ENVIRONMENT environment"